"""Phase 1 safety regression tests (21 Dec 2026 expert review).
Run: PYTHONPATH=src python3 tests/test_phase1_safety.py"""
import math, pathlib, sqlite3, sys, tempfile
import pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from stock_intel.config import load_profile
from stock_intel.signals import make_signal
from stock_intel import ranking
from stock_intel.risk import apply_portfolio_limits

P = load_profile()

def _raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False

# Bug 1: level geometry validation
def test_long_geometry_rejected():
    for entry, stop, t1, t2 in [
        (100, 105, 112, 120),   # stop above entry (long)
        (100, 95, 99, 120),     # T1 below entry
        (100, 95, 112, 110),    # T2 < T1
        (100, 100, 112, 120),   # stop == entry
        (100, 95, 100, 120),    # T1 == entry
        (100, 95, None, 120), (100, 95, 112, None),
        (100, None, 112, 120), (None, 95, 112, 120),
        (100, 95, float("nan"), 120), (float("nan"), 95, 112, 120),
        (100, float("inf"), 112, 120), (0, -5, 112, 120), (-100, -105, -90, -80),
    ]:
        assert _raises(lambda e=entry, s=stop, a=t1, b=t2:
                       make_signal("X", 90, e, s, a, b, P, confirmed=True)), (entry, stop, t1, t2)

def test_short_geometry_rejected():
    for entry, stop, t1, t2 in [
        (100, 95, 92, 88),      # stop below entry (short)
        (100, 105, 101, 88),    # T1 above entry
        (100, 105, 92, 95),     # T2 > T1
        (100, 105, 92, None), (100, 105, float("nan"), 88),
    ]:
        assert _raises(lambda e=entry, s=stop, a=t1, b=t2:
                       make_signal("X", 90, e, s, a, b, P, direction="Bearish",
                                   confirmed=True)), (entry, stop, t1, t2)

def test_override_cannot_bypass_geometry():
    assert _raises(lambda: make_signal("X", 90, 100, 105, 112, 120, P,
                                       confirmed=True,
                                       rr_override_justification="validated strategy"))
    # Override still works for valid geometry failing only R:R.
    s = make_signal("X", 90, 100, 95, 105, 110, P, confirmed=True,
                    rr_override_justification="validated strategy SC01")
    assert s.classification != "WAIT" and "override" in s.notes[-1]

def test_valid_geometry_t1_equals_t2_allowed():
    s = make_signal("X", 90, 100, 95, 112.5, 112.5, P, confirmed=True)
    assert s.classification == "STRONG BUY SETUP"

# Bug 2: portfolio limits counting existing positions
def _cand(sym, entry=100.0, stop=95.0, qty=100):
    return {"symbol": sym, "entry": entry, "stop_loss": stop, "quantity": qty}

def test_max_positions_counts_existing():
    existing = [{"symbol": f"E{i}", "quantity": 10, "entry": 100.0, "stop_loss": 95.0}
                for i in range(5)]
    out = apply_portfolio_limits([_cand("NEW")], existing, 200_000, P)
    assert out[0]["quantity"] == 0 and "max" in out[0]["portfolio_note"].lower()
    out = apply_portfolio_limits([_cand(f"N{i}") for i in range(7)], [], 200_000, P)
    assert sum(1 for o in out if o["quantity"] > 0) == 5

def test_total_value_capped_at_capital():
    existing = [{"symbol": "E", "quantity": 1900, "entry": 100.0, "stop_loss": 99.0}]
    out = apply_portfolio_limits([_cand("NEW", qty=500)], existing, 200_000, P)
    assert out[0]["quantity"] * 100 <= 200_000 - 190_000
    assert out[0]["quantity"] == 100

def test_total_open_risk_capped_configurable():
    assert P["risk"]["max_total_open_risk_pct"] == 3.75
    # Existing risk: 1000 sh x 5 = 5000 of 7500 budget (3.75% of 200k).
    existing = [{"symbol": "E", "quantity": 1000, "entry": 100.0, "stop_loss": 95.0}]
    out = apply_portfolio_limits([_cand("NEW", qty=1000)], existing, 200_000, P)
    assert out[0]["quantity"] * 5 <= 2500 and out[0]["quantity"] == 500

# Bug 3+4: snapshots supplied; fundamentals/news unavailable, not neutral-filled
def _agg():
    return pd.DataFrame([{"symbol": "FULLCO", "scanner_count": 5,
                          "weighted_scanner_count": 5.0, "category_breadth": 4,
                          "tradable": True}])

def test_full_snapshot_buy_reachable_fund_news_unavailable():
    snap = {"FULLCO": {"close": 100.0, "trend": "uptrend", "rsi14": 62.0,
                       "macd_hist": 1.0, "rel_volume": 2.0, "rs_vs_bench_pp": 15.0,
                       "avg_volume_20": 1_000_000, "bars": 260}}
    r = ranking.rank(_agg(), P, snap).iloc[0]
    assert r["total_score"] >= 65, r["total_score"]     # BUY SETUP reachable
    assert r["score_coverage_pct"] == 80                # fund+news missing
    assert r["fundamentals_status"] == "UNAVAILABLE"
    assert r["news_status"] == "UNAVAILABLE"
    assert pd.isna(r["score_fundamentals"]) and pd.isna(r["score_news"])

def test_no_snapshot_capped_and_disclosed():
    r = ranking.rank(_agg(), P, {}).iloc[0]
    assert r["score_coverage_pct"] == 20                # consensus only
    assert r["fundamentals_status"] == "UNAVAILABLE"

def test_cli_report_supplies_snapshots_from_levels_and_db():
    from stock_intel.cli import build_snapshots
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        levels = td / "levels.csv"
        pd.DataFrame([{"symbol": "FULLCO", "close": 100.0, "rsi14": 62.0,
                       "ema20": 95.0, "ema50": 90.0, "fri_volume": 2_000_000,
                       "avg_volume_20": 1_000_000}]).to_csv(levels, index=False)
        snaps = build_snapshots(levels_csv=levels)
        s = snaps["FULLCO"]
        assert s["trend"] == "uptrend" and s["rsi14"] == 62.0
        assert s["rel_volume"] == 2.0                    # real fields only
        assert s.get("bars") in (None,) or (isinstance(s.get("bars"), float)
                                            and math.isnan(s["bars"]))  # not invented
        # EOD store bars -> real indicator snapshot
        db = td / "m.db"
        con = sqlite3.connect(db)
        con.execute("CREATE TABLE ohlcv_bars (exchange TEXT, symbol TEXT, "
                    "trading_date TEXT, open REAL, high REAL, low REAL, "
                    "close REAL, volume REAL)")
        for i in range(260):
            c = 100 + i * 0.4
            con.execute("INSERT INTO ohlcv_bars VALUES ('BSE','DBCO',date('2025-01-01',?),?,?,?, ?,1000000)",
                        (f"+{i} days", c, c * 1.01, c * 0.99, c))
        con.commit(); con.close()
        snaps = build_snapshots(symbols=["DBCO"], market_db=db)
        assert snaps["DBCO"]["bars"] == 260 and snaps["DBCO"]["trend"] == "uptrend"
        assert snaps["DBCO"]["snapshot_source"].startswith("eod-store")

def test_report_labels_fundamentals_news_unavailable():
    from stock_intel import report as report_mod
    from stock_intel.config import load_scanners
    ranked = ranking.rank(_agg(), P, {})
    md = report_mod.generate_report("2026-12-22", ranked, load_scanners(), [],
                                    {"discovery_source": "test",
                                     "discovery_timestamp": "2026-12-22"})
    assert "Fundamentals: UNAVAILABLE" in md and "News: UNAVAILABLE" in md

if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_")]
    failed = 0
    for name, fn in fns:
        try:
            fn(); print(f"PASS {name}")
        except Exception as e:
            failed += 1; print(f"FAIL {name}: {type(e).__name__}: {e}")
    print(f"{len(fns)-failed}/{len(fns)} PASS")
    sys.exit(1 if failed else 0)
