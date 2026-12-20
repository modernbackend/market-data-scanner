"""Phase 3 analytics tests (runnable without pytest):
PYTHONPATH=src python3 tests/test_phase3_analytics.py

Synthetic fixtures, clearly labelled. Covers regime branches,
contradictory/missing/stale inputs, sector scoring + UNAVAILABLE
honesty, RS formula/classification, no-look-ahead, deterministic
replay, coverage disclosure, SQLite persistence.
"""
import datetime as dt
import pathlib
import sys
import tempfile

import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel.analytics import regime as R
from stock_intel.analytics import relative_strength as RS
from stock_intel.analytics import sector_rotation as S
from stock_intel.analytics import snapshot as SNAP

AS_OF = dt.date(2026, 12, 18)


def series(start, daily_pct, n=300, end=AS_OF, noise=0.0):
    dates = pd.bdate_range(end=end, periods=n).date
    vals, v = [], start
    for i in range(n):
        vals.append(v)
        v *= (1 + daily_pct / 100 + (noise if i % 2 else -noise))
    return pd.Series(vals, index=list(dates))


def test_regime_bullish_bearish_sideways():
    bull = R.classify_regime(as_of=AS_OF, benchmark_close=series(100, 0.15),
                             pct_above_ema50=75, pct_above_ema20=80,
                             adv_dec_ratio=2.0, new_highs=100, new_lows=10)
    assert bull.regime == "BULLISH" and bull.confidence > 0.5, bull
    bear = R.classify_regime(as_of=AS_OF, benchmark_close=series(200, -0.15),
                             pct_above_ema50=20, pct_above_ema20=15,
                             adv_dec_ratio=0.4, new_highs=5, new_lows=120)
    assert bear.regime == "BEARISH", bear
    flat = R.classify_regime(as_of=AS_OF, benchmark_close=series(100, 0.0),
                             pct_above_ema50=50, adv_dec_ratio=1.0)
    assert flat.regime == "SIDEWAYS", flat


def test_regime_stress_and_vix():
    crash = series(100, 0.05, n=280)
    tail = pd.bdate_range(end=AS_OF, periods=20).date
    crash = pd.concat([crash.iloc[:-20],
                       pd.Series([crash.iloc[-21] * (0.97 ** i)
                                  for i in range(1, 21)], index=list(tail))])
    r = R.classify_regime(as_of=AS_OF, benchmark_close=crash,
                          pct_above_ema50=25, adv_dec_ratio=0.3)
    assert r.regime == "HIGH_VOLATILITY_STRESS", r
    vix = R.classify_regime(as_of=AS_OF, benchmark_close=series(100, 0.1),
                            vix_close=series(30, 0.0, n=30),
                            pct_above_ema50=70)
    assert vix.regime == "HIGH_VOLATILITY_STRESS", vix


def test_regime_missing_stale_contradictory():
    none = R.classify_regime(as_of=AS_OF)
    assert none.regime == "UNAVAILABLE" and none.confidence == 0
    partial = R.classify_regime(as_of=AS_OF,
                                benchmark_close=series(100, 0.1))
    assert partial.data_coverage < 1 and partial.missing_inputs
    assert any("partial coverage" in w for w in partial.warnings)
    stale = R.classify_regime(
        as_of=AS_OF,
        benchmark_close=series(100, 0.1, end=AS_OF - dt.timedelta(days=30)),
        pct_above_ema50=70)
    fresh = R.classify_regime(as_of=AS_OF, benchmark_close=series(100, 0.1),
                              pct_above_ema50=70)
    assert stale.confidence < fresh.confidence
    assert any("stale" in w for w in stale.warnings)
    contra = R.classify_regime(as_of=AS_OF,
                               benchmark_close=series(100, 0.2),
                               pct_above_ema50=10, adv_dec_ratio=0.2,
                               new_highs=0, new_lows=200)
    assert any("contradictory" in w for w in contra.warnings), contra


def test_regime_no_lookahead():
    full = series(100, 0.1, n=320, end=AS_OF + dt.timedelta(days=28))
    a = R.classify_regime(as_of=AS_OF, benchmark_close=full,
                          pct_above_ema50=70)
    b = R.classify_regime(as_of=AS_OF,
                          benchmark_close=full[[d <= AS_OF for d in full.index]],
                          pct_above_ema50=70)
    assert a.to_dict() == b.to_dict()


def test_sector_scoring_and_unavailable():
    un = S.score_sectors(as_of=AS_OF, sector_closes=None)
    assert un["status"] == "UNAVAILABLE" and un["sectors"] == []
    out = S.score_sectors(
        as_of=AS_OF,
        sector_closes={"NIFTY IT": series(100, 0.2),
                       "NIFTY METAL": series(100, -0.15),
                       "NIFTY FMCG": series(100, 0.02)},
        benchmark_close=series(100, 0.05), benchmark_label="proxy",
        breadth={"NIFTY IT": 80}, relative_volume={"NIFTY IT": 1.4})
    assert out["status"] == "OK"
    assert out["sectors"][0]["sector"] == "NIFTY IT"
    assert out["sectors"][-1]["sector"] == "NIFTY METAL"
    assert out["sectors"][0]["classification"] in ("LEADING", "IMPROVING")
    assert out["sectors"][0]["data_coverage"] == 1.0
    assert out["sectors"][1]["data_coverage"] < 1.0  # breadth/volume missing


def _bars(specs, n=300):
    rows = []
    dates = pd.bdate_range(end=AS_OF, periods=n).date
    for isin, sym, start, daily in specs:
        v = start
        for d in dates:
            rows.append({"trading_date": d, "isin": isin, "symbol": sym,
                         "series": "A", "close": v, "volume": 100000,
                         "turnover": v * 100000})
            v *= (1 + daily / 100)
    return pd.DataFrame(rows)


def test_rs_formula_classification_liquidity():
    bars = _bars([("INE001A01001", "LEADER", 100, 0.25),
                  ("INE002A01002", "LAGGARD", 100, -0.1),
                  ("INE003A01003", "ILLIQ", 10, 0.3)])
    bars.loc[bars.symbol == "ILLIQ", "turnover"] = 1000
    out = RS.compute_relative_strength(
        as_of=AS_OF, bars=bars, benchmark_close=series(100, 0.05),
        benchmark_label="test proxy")
    assert out["status"] == "OK" and out["top30"][0]["symbol"] == "LEADER"
    leader = out["top30"][0]
    # RS = stock - benchmark, matching horizons
    assert abs(leader["rs_pct_points"]["3m"] -
               (leader["returns_pct"]["3m"]
                - out["benchmark_returns_pct"]["3m"])) < 0.05
    assert leader["classification"] in ("STRONG LEADER", "CONFIRMED LEADER")
    assert all(s["symbol"] != "ILLIQ" for s in out["top30"])  # liquidity gate
    assert any("never issues a BUY" in w for w in out["warnings"])
    un = RS.compute_relative_strength(as_of=AS_OF, bars=bars,
                                      benchmark_close=None,
                                      benchmark_label="none")
    assert un["status"] == "UNAVAILABLE" and un["top30"] == []


def test_rs_no_lookahead_and_snapshot_replay():
    bars = _bars([("INE001A01001", "AAA", 100, 0.2),
                  ("INE002A01002", "BBB", 100, 0.0),
                  ("INE003A01003", "CCC", 100, -0.05)], n=300)
    future = bars.copy()
    future["trading_date"] = [d + dt.timedelta(days=730)
                              for d in future["trading_date"]]
    future["close"] *= 10
    both = pd.concat([bars, future], ignore_index=True)
    snap1 = SNAP.build_snapshot(as_of=AS_OF, bars=both)
    snap2 = SNAP.build_snapshot(as_of=AS_OF, bars=bars)
    assert SNAP.snapshot_digest(snap1) == SNAP.snapshot_digest(snap2)
    # deterministic replay
    snap3 = SNAP.build_snapshot(as_of=AS_OF, bars=bars)
    assert SNAP.snapshot_digest(snap2) == SNAP.snapshot_digest(snap3)
    assert snap2["sector_rotation"]["status"] == "UNAVAILABLE"
    assert "NOT a NIFTY" in snap2["benchmark_label"]
    assert snap2["coverage"]["prices"].startswith("UNADJUSTED")


def test_snapshot_persistence_and_report():
    bars = _bars([("INE001A01001", "AAA", 100, 0.2),
                  ("INE002A01002", "BBB", 100, 0.01)], n=300)
    snap = SNAP.build_snapshot(as_of=AS_OF, bars=bars)
    with tempfile.TemporaryDirectory() as tmp:
        con = SNAP.connect_analytics(pathlib.Path(tmp) / "a.db")
        run_id = SNAP.persist_snapshot(con, snap)
        assert con.execute("select count(*) from regime_snapshots").fetchone()[0] == 1
        assert con.execute(
            "select count(*) from relative_strength_snapshots").fetchone()[0] >= 1
        assert con.execute(
            "select data_status from analytics_runs where run_id=?",
            (run_id,)).fetchone()[0] == "SHADOW_ONLY"
        tables = {r[0] for r in con.execute(
            "select name from sqlite_master where type='table'")}
        assert {"regime_snapshots", "sector_snapshots",
                "sector_constituents_history",
                "relative_strength_snapshots", "analytics_runs",
                "analytics_data_quality"} <= tables
    report = SNAP.render_report(snap)
    assert "SHADOW ONLY" in report and "UNAVAILABLE" in report
    for sec in "ABCDEFGHIJ":
        assert f"## {sec}." in report


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    for name, fn in fns:
        fn(); print(f"PASS {name}")
    print(f"{len(fns)}/{len(fns)} PASS")
