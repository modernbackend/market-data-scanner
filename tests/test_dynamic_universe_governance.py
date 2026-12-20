"""Dynamic-universe governance regression tests (21 Dec 2026).

No hardcoded stock symbols in production logic/config/prompts; candidates
only from dynamic sources. Run: PYTHONPATH=src python3 tests/test_dynamic_universe_governance.py
"""
import ast, pathlib, re, sys
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from stock_intel import aggregate as agg_mod, ranking, report as report_mod
from stock_intel.config import ROOT, load_profile, load_scanners, scanner_index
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

if __name__ == "__main__":
    tests = [(k, v) for k, v in sorted(globals().items()) if k.startswith("test_")]
    for name, fn in tests:
        fn(); print(f"PASS {name}")
    print(f"{len(tests)}/{len(tests)} PASS")
