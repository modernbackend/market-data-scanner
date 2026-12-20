"""Phase 3.1 RS calibration + leader validation tests (no pytest):
PYTHONPATH=src python3 tests/test_phase31_rs.py

Synthetic fixtures, clearly labelled. Covers scoring variants,
winsorisation, no-look-ahead (future bars never change past scores),
the tightened leader rule, and walk-forward split integrity.
Phase 3 v1.0 methodology must remain available and the default.
"""
import datetime as dt
import pathlib
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel.analytics import relative_strength as RS
from stock_intel.analytics import rs_calibration as C

AS_OF = dt.date(2026, 12, 18)


def _cross_section(n=200, seed=7):
    rng = np.random.default_rng(seed)
    rs3 = rng.normal(0, 20, n)
    return pd.DataFrame({
        "isin": [f"INE{i:09d}" for i in range(n)],
        "rs_1m": rs3 / 3 + rng.normal(0, 5, n),
        "rs_3m": rs3,
        "rs_6m": rs3 * 1.5 + rng.normal(0, 10, n),
        "rs_12m": rs3 * 2 + rng.normal(0, 15, n),
        "rs_acceleration": rng.normal(0, 4, n),
        "above_ema50": rs3 > 0,
        "distance_from_52w_high_pct": -np.abs(rng.normal(10, 8, n)),
        "realised_vol_pct": np.abs(rng.normal(30, 10, n)) + 5,
    })


def test_v1_preserved_and_still_default():
    assert C.DEFAULT_METHODOLOGY_VERSION == "relative-strength-v1.0"
    assert C.CANDIDATE_METHODOLOGY_VERSION != C.DEFAULT_METHODOLOGY_VERSION
    df = _cross_section()
    out = C.score_cross_section(df, variant="weighted_tanh_v1")
    assert (out["methodology_version"] == "relative-strength-v1.0").all()
    # delegates to Phase 3 _score unchanged
    row = df.iloc[0]
    expect = RS._score({"1m": row.rs_1m, "3m": row.rs_3m,
                        "6m": row.rs_6m, "12m": row.rs_12m},
                       row.rs_acceleration, bool(row.above_ema50),
                       row.distance_from_52w_high_pct)
    assert abs(out["score"].iloc[0] - expect) < 1e-9
    cand = C.score_cross_section(df, variant="robust_mad")
    assert (cand["methodology_version"]
            == "relative-strength-v2.0-candidate").all()


def test_scoring_variants_range_and_ordering():
    df = _cross_section()
    # one unambiguous leader, one unambiguous laggard
    df.loc[0, ["rs_1m", "rs_3m", "rs_6m", "rs_12m", "rs_acceleration"]] = \
        [30, 60, 90, 120, 10]
    df.loc[0, ["above_ema50", "distance_from_52w_high_pct"]] = [True, 0.0]
    df.loc[1, ["rs_1m", "rs_3m", "rs_6m", "rs_12m", "rs_acceleration"]] = \
        [-20, -40, -60, -80, -8]
    df.loc[1, ["above_ema50", "distance_from_52w_high_pct"]] = [False, -60.0]
    for variant in C.VARIANTS:
        out = C.score_cross_section(df, variant=variant)
        assert out["score"].between(0, 100).all(), variant
        assert out["score"].iloc[0] > out["score"].iloc[1], variant
        assert out["score"].idxmax() == 0, variant
        assert (out["score_coverage"] == 1.0).all(), variant
    # percentile variant spreads scores (no 95-98 bunching by design)
    pct = C.score_cross_section(df, variant="percentile")["score"]
    assert pct.quantile(0.99) - pct.quantile(0.90) > 5
    try:
        C.score_cross_section(df, variant="nope")
        raise AssertionError("unknown variant accepted")
    except ValueError:
        pass


def test_missing_horizons_reduce_coverage_not_inflate():
    df = _cross_section(50)
    df.loc[0, ["rs_3m", "rs_6m", "rs_12m"]] = np.nan
    for variant in C.VARIANTS:
        out = C.score_cross_section(df, variant=variant)
        assert out["score_coverage"].iloc[0] < 0.6, variant
        assert out["rs_horizons_available"].iloc[0] == 1, variant


def test_winsorisation_quantile_and_fixed_cap():
    s = pd.Series([float(x) for x in range(100)] + [10000.0, -10000.0])
    q = C.winsorise_series(s, method="quantile", lower_q=0.01, upper_q=0.99)
    assert q.max() < 1000 and q.min() > -1000
    cap = C.winsorise_series(s, method="fixed_cap", cap=50.0)
    assert cap.max() == 50.0 and cap.min() == -50.0
    assert C.winsorise_series(s, method="none").max() == 10000.0
    df = _cross_section()
    df.loc[0, "rs_3m"] = 5000.0  # corporate-action-like artefact
    raw = C.score_cross_section(df, variant="zscore_clipped")
    win = C.score_cross_section(df, variant="zscore_clipped",
                                winsorise="quantile",
                                lower_q=0.01, upper_q=0.99)
    # winsorising the artefact restores spread among ordinary stocks
    assert win["score"].iloc[1:].std() > raw["score"].iloc[1:].std()
    capped = C.winsorise_frame(df, method="fixed_cap", cap_multiple=3.0)
    assert capped["rs_3m"].max() == 45.0  # 3 x 15pp tanh scale
    try:
        C.winsorise_series(s, method="bogus")
        raise AssertionError("bogus winsorise accepted")
    except ValueError:
        pass


def test_volatility_adjusted_penalises_high_vol():
    df = _cross_section(100)
    df.loc[0, ["rs_1m", "rs_3m", "rs_6m", "rs_12m"]] = [10, 20, 30, 40]
    df.loc[1, ["rs_1m", "rs_3m", "rs_6m", "rs_12m"]] = [10, 20, 30, 40]
    df.loc[0, "realised_vol_pct"] = 15.0
    df.loc[1, "realised_vol_pct"] = 90.0
    df.loc[[0, 1], ["rs_acceleration", "above_ema50",
                     "distance_from_52w_high_pct"]] = [0.0, True, -5.0]
    out = C.score_cross_section(df, variant="volatility_adjusted_robust")
    assert out["score"].iloc[0] > out["score"].iloc[1]
    plain = C.score_cross_section(df, variant="robust_mad")
    assert abs(plain["score"].iloc[0] - plain["score"].iloc[1]) < 1e-9


def _bars(specs, n=300, end=AS_OF):
    rows = []
    dates = pd.bdate_range(end=end, periods=n).date
    for isin, sym, start, daily in specs:
        v = start
        for d in dates:
            rows.append({"trading_date": d, "isin": isin, "symbol": sym,
                         "series": "A", "close": v, "volume": 100000,
                         "turnover": v * 100000})
            v *= (1 + daily / 100)
    return pd.DataFrame(rows)


def test_no_lookahead_future_bars_do_not_change_past_scores():
    specs = [("INE001A01001", "AAA", 100, 0.25),
             ("INE002A01002", "BBB", 100, 0.0),
             ("INE003A01003", "CCC", 100, -0.1),
             ("INE004A01004", "DDD", 50, 0.1)]
    bars = _bars(specs)
    bench_dates = pd.bdate_range(end=AS_OF, periods=300).date
    bench = pd.Series([100 * (1.0005 ** i) for i in range(300)],
                      index=list(bench_dates))
    past = RS.compute_relative_strength(as_of=AS_OF, bars=bars,
                                        benchmark_close=bench,
                                        benchmark_label="test proxy")
    future = bars.copy()
    future["trading_date"] = [d + dt.timedelta(days=730)
                              for d in future["trading_date"]]
    future["close"] *= 0.01  # catastrophic future crash
    both = pd.concat([bars, future], ignore_index=True)
    bench_future = pd.concat(
        [bench, pd.Series([1.0], index=[AS_OF + dt.timedelta(days=730)])])
    with_future = RS.compute_relative_strength(
        as_of=AS_OF, bars=both, benchmark_close=bench_future,
        benchmark_label="test proxy")
    assert past["top30"] == with_future["top30"]
    # calibration layer: same point-in-time cross-section -> same scores,
    # regardless of what happens after as_of (features are as_of-bound)
    feats = pd.DataFrame(past["stocks"])
    feats = feats.rename(columns={})
    rs_cols = pd.DataFrame(feats["rs_pct_points"].tolist())
    feats["rs_1m"], feats["rs_3m"] = rs_cols["1m"], rs_cols["3m"]
    feats["rs_6m"], feats["rs_12m"] = rs_cols["6m"], rs_cols["12m"]
    feats["realised_vol_pct"] = 30.0
    for variant in C.VARIANTS:
        a = C.score_cross_section(feats, variant=variant)["score"]
        b = C.score_cross_section(feats.copy(), variant=variant)["score"]
        assert (a == b).all(), variant


def test_leader_rule_improving_short_negative_intermediate_never_confirms():
    # strong short-term improvement, negative 3m/6m, huge score
    rs = {"1m": 25.0, "3m": -8.0, "6m": -15.0, "12m": -20.0}
    for score in (70.0, 90.0, 99.0):
        v2 = C.classify_leader_v2(
            score=score, rs=rs, accel=20.0, above_ema20=True,
            above_ema50=True, dist_high=-2.0, relative_volume=2.0,
            liquidity_eligible=True, sessions=252)
        assert v2 != "CONFIRMED LEADER", (score, v2)
        v1 = C.classify_leader_v1(score=score, rs=rs, accel=20.0,
                                  above_ema50=True, dist_high=-2.0)
        assert v1 != "CONFIRMED LEADER", (score, v1)
    # missing intermediate evidence cannot confirm under v2 either
    v2 = C.classify_leader_v2(
        score=97.0, rs={"1m": 50.0, "3m": None, "6m": None},
        accel=50.0, above_ema20=True, above_ema50=True, dist_high=0.0,
        relative_volume=1.5, liquidity_eligible=True, sessions=70)
    assert v2 != "CONFIRMED LEADER"
    # genuine confirmed leader passes v2
    ok = C.classify_leader_v2(
        score=85.0, rs={"1m": 8.0, "3m": 20.0, "6m": 35.0},
        accel=1.0, above_ema20=True, above_ema50=True, dist_high=-3.0,
        relative_volume=1.2, liquidity_eligible=True, sessions=200)
    assert ok == "CONFIRMED LEADER"
    # each tightened gate individually blocks confirmation
    base = dict(score=85.0, rs={"1m": 8.0, "3m": 20.0, "6m": 35.0},
                accel=1.0, above_ema20=True, above_ema50=True,
                dist_high=-3.0, relative_volume=1.2,
                liquidity_eligible=True, sessions=200)
    for override in ({"above_ema50": False}, {"dist_high": -25.0},
                     {"liquidity_eligible": False}, {"sessions": 80},
                     {"score": 70.0},
                     {"rs": {"1m": 8.0, "3m": 2.0, "6m": 35.0}},
                     {"rs": {"1m": 8.0, "3m": 20.0, "6m": -1.0}}):
        kw = {**base, **override}
        assert C.classify_leader_v2(**kw) != "CONFIRMED LEADER", override
    # gates rejected by validation replay do NOT block by default
    # (pullback/decelerating leaders outperformed extended ones),
    # but remain available as explicit opt-in config
    pullback = {**base, "above_ema20": False, "relative_volume": 0.3,
                "accel": -20.0,
                "rs": {"1m": -30.0, "3m": 20.0, "6m": 35.0}}
    assert C.classify_leader_v2(**pullback) == "CONFIRMED LEADER"
    strict = C.LeaderV2Config(require_above_ema20=True,
                              min_relative_volume=0.7, min_accel_pp=-5.0)
    assert C.classify_leader_v2(**pullback, config=strict) \
        != "CONFIRMED LEADER"


def test_walk_forward_split_integrity():
    splits = C.walk_forward_splits(n_sessions=259, min_history=126,
                                   horizon=60, step=5)
    assert splits and splits[0] == (126, 186)
    for formation, end in splits:
        assert formation >= 126
        assert end == formation + 60
        assert end < 259  # forward window fully inside stored history
    assert [f for f, _ in splits] == sorted(f for f, _ in splits)
    # non-overlapping sensitivity: step >= horizon
    nonov = C.walk_forward_splits(n_sessions=259, min_history=126,
                                  horizon=20, step=20)
    for (f1, e1), (f2, _) in zip(nonov, nonov[1:]):
        assert f2 >= e1
    assert C.walk_forward_splits(n_sessions=100, min_history=126,
                                 horizon=60) == []


def test_score_concentration_audit():
    conc = C.score_concentration([97.8, 97.5, 96.0, 95.8, 50.0, 10.0])
    assert conc["n"] == 6 and conc["top30_range"] == 87.8
    assert C.score_concentration([]) == {"n": 0}


if __name__ == "__main__":
    fns = [(n, f) for n, f in sorted(globals().items())
           if n.startswith("test_") and callable(f)]
    for name, fn in fns:
        fn(); print(f"PASS {name}")
    print(f"{len(fns)}/{len(fns)} PASS")
