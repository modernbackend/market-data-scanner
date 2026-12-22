"""Smoke tests: python -m pytest tests/  (or run directly)."""
import pathlib, sys
import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from stock_intel import aggregate as agg_mod, indicators, ingest, ranking
from stock_intel.backtest import run_event_backtest
from stock_intel.config import ROOT, load_profile, load_scanners, scanner_index, load_universe
from stock_intel.filters import apply_filters
from stock_intel.risk import position_size
from stock_intel.signals import make_signal

def test_sample_pipeline():
    # Sample file = raw Fri 18 Dec 2026 snapshot (277 rows, 202 symbols,
    # incl. SC04's 56 rows). Under the audited 20-scanner config SC04 is
    # reserve/disabled, so aggregation excludes it: 177 symbols remain;
    # top two tie at 5 scanners / 4 categories (derived from sample data,
    # no symbol hardcoded as an expectation of preference).
    profile, scanners = load_profile(), load_scanners()
    results = ingest.from_long_csv(ROOT / "data/sample/scanner_results_2026-12-18.csv")
    assert len(results) == 277 and results["symbol"].nunique() == 202
    agg = agg_mod.aggregate(results, scanner_index(scanners))
    assert len(agg) == 177
    assert set(agg.head(2)["symbol"]) <= set(results["symbol"])
    assert (agg.head(2)["scanner_count"] == 5).all()
    assert (agg.head(2)["category_breadth"] == 4).all()
    agg = apply_filters(agg, profile, load_universe(profile))
    ranked = ranking.rank(agg, profile)
    assert ranked.iloc[0]["symbol"] in set(results["symbol"])
    assert ranked["total_score"].between(0, 100).all()
    # Overlay gate: every tradable row ranks above every non-tradable row.
    if (~ranked["tradable"]).any():
        assert ranked.loc[ranked["tradable"], "rank"].max() < \
            ranked.loc[~ranked["tradable"], "rank"].min()

def test_audited_scanner_config():
    from collections import Counter
    scanners = load_scanners()
    assert len(scanners) == 22
    enabled = [s for s in scanners if s["enabled"]]
    assert len(enabled) == 20
    assert Counter(s["category"] for s in enabled) == {
        "ema_trend": 3, "rsi_momentum": 3, "volume_breakout": 3,
        "price_breakout": 3, "swing": 2, "reversal_pullback": 2,
        "intraday_momentum": 2, "relative_strength": 2}
    by_id = scanner_index(scanners)
    # Broken + reserve retained for history, never signal-eligible.
    for sid in ("SC02", "SC04"):
        assert not by_id[sid]["enabled"] and not by_id[sid]["signal_eligible"]
    assert by_id["SC04"]["status"] == "reserve"
    # Weakest scanner: enabled methodology reference at low weight.
    assert by_id["SC20"]["enabled"] and by_id["SC20"]["weight"] == 0.25
    urls = [s["url"] for s in scanners]
    assert len(urls) == len(set(urls))
    assert all(u.startswith("https://chartink.com/screener/") for u in urls)
    for s in scanners:
        assert s["audit_date"] == "2026-12-20"
        assert s["snapshot_date"] == "2026-12-18"
        assert isinstance(s["snapshot_result_count"], int)

def test_reserve_and_low_weight_aggregation():
    scanners = load_scanners()
    df = pd.DataFrame([
        {"symbol": "DUALCO", "scanner_id": sid, "detected_at": "2026-12-18",
         "close": 100, "pct_change": 0, "volume": 1_000_000, "source": "test"}
        for sid in ("SC04", "SC20", "SC19")])
    agg = agg_mod.aggregate(df, scanner_index(scanners))
    row = agg.iloc[0]
    assert row["scanner_count"] == 2            # SC04 reserve excluded
    assert row["weighted_scanner_count"] == 1.25  # SC19 1.0 + SC20 0.25
    assert row["category_breadth"] == 1         # both reversal_pullback

def test_liquidity_overlay_flags():
    profile = load_profile()
    agg = pd.DataFrame([
        {"symbol": "VENTIVE", "scanner_count": 1, "category_breadth": 1,
         "close": 800.0, "volume": 5_000},
        {"symbol": "DUALCO", "scanner_count": 1, "category_breadth": 1,
         "close": 1500.0, "volume": 5_000_000}])
    out = apply_filters(agg, profile, {"DUALCO"})
    ventive = out[out["symbol"] == "VENTIVE"].iloc[0]
    assert not ventive["tradable"]  # illiquid gate, NOT index membership
    assert "outside NIFTY 200" not in ventive["filter_flags"]
    assert ventive["nifty200_overlay"] == "non-member"
    assert "illiquid" in ventive["filter_flags"]
    dualco = out[out["symbol"] == "DUALCO"].iloc[0]
    assert dualco["tradable"]
    assert "unverified" in dualco["filter_warnings"]  # avg vol not supplied

def test_broken_scanner_excluded():
    # SC02 (broken) contributes nothing; SC04 reserve likewise (see above).
    scanners = load_scanners()
    df = pd.DataFrame([{"symbol": "DUALCO", "scanner_id": "SC02",
                        "detected_at": "2026-12-18", "close": 1, "pct_change": 0,
                        "volume": 1, "source": "test"}])
    assert agg_mod.aggregate(df, scanner_index(scanners)).empty

def test_indicators_and_sizing():
    idx = pd.bdate_range("2025-01-01", periods=260)
    close = pd.Series(np.linspace(100, 200, 260), index=idx)
    df = pd.DataFrame({"open": close, "high": close * 1.01, "low": close * 0.99,
                       "close": close, "volume": 1_000_000}, index=idx)
    snap = indicators.snapshot(df, close)
    assert snap["trend"] == "uptrend" and snap["ema200"] == snap["ema200"]
    ps = position_size(200_000, 500, 490, risk_pct=0.75)
    assert ps["quantity"] <= 150 and ps["position_value"] <= 50_000

def test_signal_rr_gate():
    profile = load_profile()
    bad = make_signal("X", 90, 100, 95, 105, 110, profile)   # T1 1.0R
    assert bad.classification == "WAIT"
    good = make_signal("X", 90, 100, 95, 112, 120, profile, confirmed=True)
    assert good.classification == "STRONG BUY SETUP"

def test_signal_rr_gate_t1_1_5_t2_2():
    # Decided 21 Dec 2026: pass iff T1 >= 1.5R AND T2 >= 2.0R.
    profile = load_profile()
    assert profile["risk"]["target1_min_r"] == 1.5
    assert profile["risk"]["target2_min_r"] == 2.0
    # Long pass: entry 100, SL 95 (risk 5), T1 107.5 = 1.5R, T2 112.5 = 2.5R
    ok = make_signal("X", 90, 100, 95, 107.5, 112.5, profile, confirmed=True)
    assert ok.target1_r == 1.5 and ok.target2_r == 2.5
    assert ok.classification == "STRONG BUY SETUP", ok.notes
    # T2 short: 1.5R / 1.9R -> WAIT
    t2short = make_signal("X", 90, 100, 95, 107.5, 109.5, profile, confirmed=True)
    assert t2short.classification == "WAIT" and "T2 1.9R" in t2short.notes[0]
    # T1 short: 1.4R / 3.0R -> WAIT
    t1short = make_signal("X", 90, 100, 95, 107, 115, profile, confirmed=True)
    assert t1short.classification == "WAIT" and "T1 1.4R" in t1short.notes[0]
    # Missing T2 -> rejected (Phase 1 safety: geometry validation)
    try:
        make_signal("X", 90, 100, 95, 107.5, None, profile, confirmed=True)
        raise AssertionError("missing T2 must raise ValueError")
    except ValueError:
        pass
    # Short-side mirror: entry 100, SL 105, T1 92.5 = 1.5R, T2 87.5 = 2.5R
    short_ok = make_signal("X", 90, 100, 105, 92.5, 87.5, profile,
                           direction="Bearish", confirmed=True)
    assert short_ok.target1_r == 1.5 and short_ok.target2_r == 2.5
    assert short_ok.classification != "WAIT", short_ok.notes
    short_bad = make_signal("X", 90, 100, 105, 92.5, 90.5, profile,
                            direction="Bearish", confirmed=True)  # T2 1.9R
    assert short_bad.classification == "WAIT"

def test_backtest_no_lookahead():
    idx = pd.bdate_range("2026-01-01", periods=40)
    close = pd.Series(np.linspace(100, 140, 40), index=idx)
    df = pd.DataFrame({"open": close, "high": close * 1.005, "low": close * 0.995,
                       "close": close, "volume": 1_000_000}, index=idx)
    sig = pd.DataFrame([{"symbol": "X", "signal_date": idx[5].strftime("%Y-%m-%d"),
                         "direction": "long"}])
    out = run_event_backtest({"X": df}, sig, oos_start=idx[20].strftime("%Y-%m-%d"))
    assert out["overall"]["trades"] == 1
    # Entry must be next bar's open, not signal-day close.
    assert out["trades"].iloc[0]["entry"] == round(float(close.iloc[6]), 2)

if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn(); print(f"PASS {name}")
