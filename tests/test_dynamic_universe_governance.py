"""Dynamic-universe governance regression tests (21 Dec 2026).

No hardcoded stock symbols in production logic/config/prompts; candidates
only from dynamic sources. Run: PYTHONPATH=src python3 tests/test_dynamic_universe_governance.py
"""
import ast, pathlib, re, sys
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from stock_intel import aggregate as agg_mod, ranking, report as report_mod
from stock_intel.config import ROOT, load_profile, load_scanners, scanner_index, load_universe
from stock_intel.filters import apply_filters, overlay_metrics
from stock_intel.monitoring import (dynamic_monitoring_universe,
                                    load_monitoring_rules, refresh_tracking)
from stock_intel.signals import make_signal
from stock_intel.universes import candidate_symbols, discovery_symbols

# The five formerly hardcoded symbols must not appear in production code/config.
FORMER = ["GROWW", "KALYANKJIL", "BANKBARODA", "MEESHO"]  # BSE = exchange name, checked separately
ALLOW = {"NSE", "BSE", "INR", "IST", "EMA", "RSI", "MACD", "VWAP", "ISIN", "EQ",
         "ETF", "SME", "REIT", "BUY", "SELL", "WAIT", "HOLD", "AVOID", "STRONG",
         "WEAK", "NEUTRAL", "BULLISH", "BEARISH", "SIDEWAYS", "LEADING",
         "LAGGING", "IMPROVING", "WEAKENING", "CANDIDATE", "REJECT", "PAPER",
         "SHADOW", "ONLY", "MANUAL", "REQUIRED", "UNAVAILABLE", "DATA",
         "SETUP", "QUALIFYING", "VERIFIED", "UNVERIFIED", "STALE",
         "DISCREPANCY", "SECONDARY", "UNADJUSTED", "ADJUSTED", "SPLIT",
         "BONUS", "OTHER", "FAILED", "BLOCKED", "EXCLUDE", "ADAPT", "MIS",
         "CNC", "ORB", "FII", "DII", "VIX", "GIFT", "NIFTY", "BANK", "MIDCAP",
         "SMALLCAP", "USDINR", "INE", "INF", "CM", "STK", "T2T", "API",
         "URL", "HTTP", "CSV", "JSON", "UTC", "SL", "T1", "T2", "NA", "OK",
         # exchange file column aliases / status words, not tickers:
         "SYMBOL", "ISINNUMBER", "SCRIPCODE", "SCCODE", "SECURITYCODE",
         "CODE", "SCRIPCD", "FININSTRMID", "SCRIPID", "SECURITYID",
         "SCRIPNAMEID", "SHORTNAME", "TCKRSYMB", "SCRIPNAME", "SCNAME",
         "SECURITYNAME", "COMPANYNAME", "NAME", "NAMEOFCOMPANY",
         "FININSTRMNM", "GROUP", "SCGROUP", "SERIES", "SCTYSRS",
         "CATEGORY", "ISINCODE", "ISINNO", "LISTINGDATE", "DATEOFLISTING",
         "LISTDATE", "STATUS", "SCRIPSTATUS", "TRADINGSTATUS",
         "SUSPENDED", "INACTIVE", "DELISTED", "TRADDT", "OPNPRIC",
         "CLSPRIC", "OPEN", "CLOSE", "TOTTRDQTY", "HIGH", "LOW", "DATE",
         "TRADINGDATE", "TIMESTAMP", "RIGHTS", "MERGER", "DIVIDEND",
         "PARTIAL"}

def _prod_files():
    return [p for p in (ROOT / "src").rglob("*.py")] + \
           [p for p in (ROOT / "config").glob("*.yaml")]

def test_01_no_hardcoded_symbol_lists_in_production():
    for p in _prod_files():
        text = p.read_text()
        for sym in FORMER:
            assert not re.search(rf"\b{sym}\b", text), (p, sym)
        # No list/tuple/set literal of >=2 ticker-like strings in code.
        if p.suffix == ".py":
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
                    vals = [e.value for e in node.elts
                            if isinstance(e, ast.Constant) and isinstance(e.value, str)]
                    tickers = [v for v in vals if re.fullmatch(r"[A-Z][A-Z0-9&-]{2,14}", v)
                               and v not in ALLOW and not v.startswith("SC0")
                               and not v.startswith("SC1") and not v.startswith("SC2")]
                    assert len(tickers) < 2, (p, tickers)
    # Config: no symbol-list keys at all.
    for p in (ROOT / "config").glob("*.yaml"):
        assert not re.search(r"(?im)^\s*(symbols|permanent_watchlist|watchlist|pinned|favourites?|preferred)\s*:",
                             p.read_text()), p

def test_02_no_symbol_specific_conditions():
    pat = re.compile(r"""(symbol|sym|ticker)\s*(==|!=|in)\s*[\[{(]?\s*["'][A-Z]""")
    for p in (ROOT / "src").rglob("*.py"):
        for i, line in enumerate(p.read_text().splitlines(), 1):
            assert not pat.search(line), (p, i, line)

def _results(rows):
    df = pd.DataFrame(rows, columns=["symbol", "scanner_id", "detected_at", "source"])
    df["close"] = 100.0; df["pct_change"] = 1.0; df["volume"] = 100000
    return df

def _ranked(symbols, tradable=None):
    n = len(symbols)
    return pd.DataFrame({"symbol": symbols, "rank": range(1, n + 1),
                         "scanner_count": [3] * n, "category_breadth": [2] * n,
                         "total_score": [80 - i for i in range(n)],
                         "score_coverage_pct": [55] * n, "filter_flags": [""] * n,
                         "tradable": tradable or [True] * n})

def test_03_discovery_driven_by_source_results():
    res = _results([("ALPHA", "SC01", "2026-12-21", "test"),
                    ("BETA", "SC03", "2026-12-21", "test")])
    assert discovery_symbols(res) == ["ALPHA", "BETA"]
    agg = agg_mod.aggregate(res, scanner_index(load_scanners()))
    assert set(agg["symbol"]) == {"ALPHA", "BETA"}

def test_04_new_entrants_eligible():
    before = candidate_symbols(_ranked(["ALPHA", "BETA"]))
    after = candidate_symbols(_ranked(["ALPHA", "BETA", "NEWCO"]))
    assert "NEWCO" not in before and "NEWCO" in after
    tracked = refresh_tracking({"combined": before}, after)
    assert "NEWCO" in tracked["added"]

def test_05_removal_removes_candidate():
    after = candidate_symbols(_ranked(["ALPHA"]))
    assert "BETA" not in after
    tracked = refresh_tracking({"combined": ["ALPHA", "BETA"]}, after)
    assert tracked["removed"] == ["BETA"] and "BETA" not in tracked["combined"]

def test_06_no_fallback_reintroduction():
    # Legacy symbol-list config is ignored by rule loading and tracking.
    rules = load_monitoring_rules(intraday={"tracking": {"max_tracked_candidate_symbols": 2},
                                            "watchlist": {"permanent": ["GHOSTCO"]},
                                            "permanent_watchlist": ["GHOSTCO"]})
    assert rules["max_tracked_candidate_symbols"] == 2
    tracked = dynamic_monitoring_universe(["ALPHA"], rules=rules)
    assert "GHOSTCO" not in tracked["combined"]
    assert not (ROOT / "config" / "monitoring_coverage.yaml").exists()

def test_07_intraday_dynamic_ranking_based():
    cands = [f"C{i:02d}" for i in range(30)]
    t = dynamic_monitoring_universe(cands, position_symbols=["POSCO"],
                                    event_symbols=["EVTCO"])
    assert t["candidates"] == cands[:25]           # rank order, limit applied
    assert t["positions"] == ["POSCO"] and t["events"] == ["EVTCO"]
    assert len(t["combined"]) == 27                # positions never displace
    t2 = refresh_tracking(t, cands[5:])            # eligibility failure/removal
    assert "C00" in t2["removed"]

def test_08_report_never_inserts_unevidenced_stocks():
    md = report_mod.generate_report("2026-12-22", _ranked(["ALPHA"]),
                                    load_scanners(), signals=[],
                                    context={"discovery_source": "test-src",
                                             "discovery_timestamp": "2026-12-22T08:30"})
    assert "ALPHA" in md and "test-src" in md and "NO QUALIFYING SETUP" in md
    for sym in FORMER:
        assert sym not in md
    empty = report_mod.generate_report("2026-12-22", pd.DataFrame(
        columns=["symbol", "rank", "tradable"]), load_scanners(), signals=[])
    assert "NO QUALIFYING SETUP" in empty

def test_09_exchange_behaviour_metadata_driven():
    from stock_intel.instruments import classify
    def listing(exchange, series):
        return {"exchange": exchange, "series": series, "name": "Synth Co",
                "isin": "INE000A01001", "status": "ACTIVE", "symbol": "SYNTHCO"}
    # SME flag follows (exchange, series) metadata, not the symbol name.
    assert classify([listing("NSE", "SM")])["is_sme"]
    assert classify([listing("BSE", "M")])["is_sme"]
    assert not classify([listing("NSE", "EQ")])["is_sme"]
    assert not classify([listing("BSE", "A")])["is_sme"]

def test_10_identical_attributes_identical_treatment():
    profile = load_profile()
    a = make_signal("ALPHA", 80, 100, 95, 112, 120, profile, confirmed=True)
    b = make_signal("ZZZZCO", 80, 100, 95, 112, 120, profile, confirmed=True)
    assert (a.classification, a.risk_reward, a.confidence) == \
           (b.classification, b.risk_reward, b.confidence)
    ranked = ranking.rank(pd.DataFrame({
        "symbol": ["ALPHA", "ZZZZCO"], "scanner_count": [4, 4],
        "category_breadth": [3, 3], "weighted_consensus": [4.0, 4.0],
        "tradable": [True, True]}), profile)
    scores = dict(zip(ranked["symbol"], ranked["total_score"]))
    assert scores["ALPHA"] == scores["ZZZZCO"]

def _agg(rows):
    base = {"scanner_count": 4, "category_breadth": 3,
            "weighted_consensus": 4.0, "close": 500.0, "volume": 5_000_000}
    return pd.DataFrame([{**base, **r} for r in rows])

def _snap(symbols, **kw):
    base = {"close": 500.0, "avg_volume_20": 2_000_000, "bars": 300}
    return {s: {**base, **kw} for s in symbols}

def test_11_outside_nifty200_qualifying_enters_candidates():
    profile = load_profile()
    agg = _agg([{"symbol": "OUTSIDER"}, {"symbol": "INSIDER"}])
    out = apply_filters(agg, profile, {"INSIDER"}, _snap(["OUTSIDER", "INSIDER"]))
    ranked = ranking.rank(out, profile)
    assert "OUTSIDER" in candidate_symbols(ranked)
    row = out[out["symbol"] == "OUTSIDER"].iloc[0]
    assert row["tradable"] and row["nifty200_overlay"] == "non-member"

def test_12_inside_nifty200_nonqualifying_still_rejected():
    profile = load_profile()
    agg = _agg([{"symbol": "INSIDER", "close": 10.0}])  # penny, member
    out = apply_filters(agg, profile, {"INSIDER"},
                        _snap(["INSIDER"], close=10.0, avg_volume_20=100, bars=10))
    row = out.iloc[0]
    assert not row["tradable"] and row["nifty200_overlay"] == "member"
    assert "INSIDER" not in candidate_symbols(ranking.rank(out, profile))

def test_13_membership_no_ranking_bonus_twin():
    profile = load_profile()
    agg = _agg([{"symbol": "MEMBERCO"}, {"symbol": "NONMEMCO"}])
    out = apply_filters(agg, profile, {"MEMBERCO"},
                        _snap(["MEMBERCO", "NONMEMCO"]))
    ranked = ranking.rank(out, profile)
    scores = dict(zip(ranked["symbol"], ranked["total_score"]))
    assert scores["MEMBERCO"] == scores["NONMEMCO"]
    assert set(candidate_symbols(ranked)) == {"MEMBERCO", "NONMEMCO"}

def test_14_former_symbols_no_special_treatment():
    profile = load_profile()
    former = FORMER + ["BSE"]
    agg = _agg([{"symbol": s} for s in former] + [{"symbol": "PLAINCO"}])
    snaps = _snap(former + ["PLAINCO"])
    with_former = apply_filters(agg, profile, set(), snaps)
    without = apply_filters(_agg([{"symbol": "PLAINCO"}]), profile, set(), snaps)
    # Identical data -> identical flags/tradability, former symbols included.
    assert set(with_former["filter_flags"]) == {without.iloc[0]["filter_flags"]}
    assert with_former["tradable"].all() == without.iloc[0]["tradable"]
    ranked = ranking.rank(with_former, profile)
    assert len(set(ranked["total_score"])) == 1  # no symbol preference
    # Removing them changes nothing for the remaining identical row.
    assert candidate_symbols(ranked) and "PLAINCO" in candidate_symbols(ranked)

def test_15_overlay_metrics_and_unavailable_fail_safe():
    profile = load_profile()
    agg = _agg([{"symbol": "MEMBERCO"}, {"symbol": "NONMEMCO"},
                {"symbol": "PENNYCO", "close": 5.0}])
    snaps = _snap(["MEMBERCO", "NONMEMCO", "PENNYCO"])
    snaps["PENNYCO"]["close"] = 5.0
    out = apply_filters(agg, profile, {"MEMBERCO", "PENNYCO"}, snaps)
    om = overlay_metrics(out)
    assert om == {"overlay_status": "available", "discoveries": 3,
                  "members": 2, "non_members": 1, "tradable_members": 1,
                  "tradable_non_members": 1}
    # Missing/unverified overlay: membership unknown, gates unchanged.
    import copy, warnings
    prof = copy.deepcopy(profile)
    prof["filters"]["universe_file"] = "data/universe/does-not-exist.txt"
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        assert load_universe(prof) == set() and w  # warned, not silent
    out2 = apply_filters(agg, profile, set(), snaps)
    assert (out2["nifty200_overlay"] == "UNAVAILABLE").all()
    assert list(out2["tradable"]) == list(out["tradable"])
    assert overlay_metrics(out2)["overlay_status"] == "UNAVAILABLE"

def test_16_missing_history_explicit_warning_not_silent():
    import copy
    profile = load_profile()
    agg = _agg([{"symbol": "NOHISTCO"}])
    snap = {"NOHISTCO": {"close": 500.0, "avg_volume_20": 2_000_000}}  # no bars
    row = apply_filters(agg, profile, set(), snap).iloc[0]
    assert "price history unverified" in row["filter_warnings"]
    assert row["tradable"]  # warning-only under default policy
    # Configured strict policy: missing history becomes hard exclusion.
    strict = copy.deepcopy(profile)
    strict["filters"]["require_verified_history"] = True
    row2 = apply_filters(agg, strict, set(), snap).iloc[0]
    assert not row2["tradable"] and "history unverified" in row2["filter_flags"]
    # Verified history at/above minimum: no warning, no exclusion.
    ok = apply_filters(agg, profile, set(), _snap(["NOHISTCO"])).iloc[0]
    assert ok["tradable"] and "history" not in ok["filter_warnings"]

def test_17_insufficient_verified_history_excluded():
    profile = load_profile()
    out = apply_filters(_agg([{"symbol": "NEWCO"}]), profile, {"NEWCO"},
                        _snap(["NEWCO"], bars=10))
    row = out.iloc[0]
    assert not row["tradable"] and "insufficient price history" in row["filter_flags"]

def test_18_missing_price_and_liquidity_visible_warnings():
    profile = load_profile()
    agg = _agg([{"symbol": "NODATACO", "close": None, "volume": None}])
    out = apply_filters(agg, profile, set(), {"NODATACO": {"bars": 300}})
    row = out.iloc[0]
    assert "price unverified" in row["filter_warnings"]
    assert "liquidity unverified" in row["filter_warnings"]
    assert row["tradable"]  # warning-only preserves tradability

def test_19_scanner_day_volume_proxy_identified():
    profile = load_profile()
    agg = _agg([{"symbol": "PROXYCO", "volume": 5_000_000}])
    snap = {"PROXYCO": {"close": 500.0, "bars": 300}}  # no avg volume
    row = apply_filters(agg, profile, set(), snap).iloc[0]
    assert "scanner-day volume proxy" in row["filter_warnings"]
    assert row["tradable"]

def test_20_section_e_warnings_separate_from_exclusions():
    profile = load_profile()
    agg = _agg([{"symbol": "WARNCO"}, {"symbol": "PENNYCO", "close": 5.0}])
    snaps = {"WARNCO": {"close": 500.0, "avg_volume_20": 2_000_000},  # no bars
             "PENNYCO": {"close": 5.0, "avg_volume_20": 2_000_000, "bars": 300}}
    out = apply_filters(agg, profile, {"PENNYCO"}, snaps)
    ranked = ranking.rank(out, profile)
    ranked["source"] = "test-src"; ranked["source_timestamp"] = "2026-12-22T08:30"
    md = report_mod.generate_report("2026-12-22", ranked, load_scanners(), signals=[],
                                    context={"discovery_source": "test-src",
                                             "discovery_timestamp": "2026-12-22T08:30"})
    sec_e = md.split("## Section E")[1].split("## Section F")[0]
    assert "### Hard exclusions" in sec_e and "### Data-quality warnings" in sec_e
    excl_part = sec_e.split("### Hard exclusions")[1].split("### Data-quality warnings")[0]
    warn_part = sec_e.split("### Data-quality warnings")[1]
    assert "PENNYCO" in excl_part and "test-src" in excl_part
    assert "2026-12-22T08:30" in excl_part
    # Tradable WARNCO warning visible, in warnings table only.
    assert "WARNCO" in warn_part and "price history unverified" in warn_part
    assert "WARNCO" not in excl_part
    assert "test-src" in warn_part and "2026-12-22T08:30" in warn_part

def test_21_membership_zero_effect_and_former_symbols_neutral():
    # Re-assert with warnings present: membership/former symbols change nothing.
    profile = load_profile()
    syms = ["MEMBERCO", "OUTSIDER"] + FORMER + ["BSE", "PLAINCO"]
    agg = _agg([{"symbol": s} for s in syms])
    snaps = {s: {"close": 500.0, "avg_volume_20": 2_000_000} for s in syms}
    out = apply_filters(agg, profile, {"MEMBERCO"}, snaps)
    assert out["tradable"].all()
    assert len(set(out["filter_warnings"])) == 1
    ranked = ranking.rank(out, profile)
    assert len(set(ranked["total_score"])) == 1
    assert "OUTSIDER" in candidate_symbols(ranked)


if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    for name, fn in tests:
        fn(); print(f"PASS {name}")
    print(f"{len(tests)}/{len(tests)} PASS")
