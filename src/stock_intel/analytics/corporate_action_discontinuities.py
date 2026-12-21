"""Corporate-action discontinuity DETECTION (Phase 3.1, SHADOW_ONLY).

Detection only — this module never adjusts prices. Stored BSE bars are
UNADJUSTED and no corporate-action file has been ingested, so splits /
bonuses appear as overnight close-to-close jumps that are not economic
returns. This scanner flags candidate discontinuities in stored bars
so affected series can be labelled unreliable until an official
corporate-action source is ingested and a tested adjustment framework
(separate work) exists.

Method (evidence, not proof):
- Only session-adjacent bar pairs are eligible for a suspect flag: the
  previous stored bar must be the immediately preceding session in the
  supplied/derived trading calendar. A large move after a suspension
  gap is reported separately and never called a corporate action.
- ratio = close / prev_close. Suspect when the ratio is within
  ``ratio_tol`` (relative) of a known split/bonus/consolidation factor
  (e.g. 1/2 for a 1:1 bonus or 2-for-1 split, 2/3 for 1:2 bonus,
  1/5, 1/10, 2, 5, ...) and |return| >= ``min_abs_return``.
- Large adjacent moves matching no factor are LARGE_MOVE_UNEXPLAINED
  (could be genuine news, a rights/dividend effect, or bad data).
- Strength tier uses the open: on a genuine ex-date the exchange
  resets the reference price, so the open already reflects the factor
  and close/open is an ordinary intraday move. A -20% lower-circuit
  crash also produces ratio 0.80 (indistinguishable from a 1:4 bonus
  by close alone — in the Phase 3.1 eligible-universe scan 108 of 132
  close-ratio matches were factor 0.80 and 81% of those fell >10%
  intraday), but it opens near prev_close and falls during the day.
  SUSPECT_CA_STRONG therefore also requires |close/open - 1| <= 10%;
  close-only matches are SUSPECT_CA_WEAK (flagged, likely circuit or
  news). Volume ratio vs the prior-20-session median is attached as
  supporting evidence, never a gate.
"""
from __future__ import annotations

import dataclasses

import pandas as pd

METHODOLOGY_VERSION = "ca-discontinuity-detection-v1.0"

# factor -> human label. Bonus a:b => price scales by b/(a+b);
# split FV x->y => y/x; consolidation is the inverse direction.
FACTORS: dict[float, str] = {
    0.10: "10-for-1 split (e.g. FV 10->1)",
    1 / 6: "bonus 5:1 or equivalent",
    0.20: "5-for-1 split / bonus 4:1",
    0.25: "4-for-1 split / bonus 3:1",
    1 / 3: "3-for-1 split / bonus 2:1",
    0.40: "bonus 3:2",
    3 / 7: "bonus 4:3",
    0.50: "2-for-1 split / bonus 1:1",
    5 / 9: "bonus 4:5",
    0.60: "bonus 2:3",
    2 / 3: "bonus 1:2",
    0.75: "bonus 1:3",
    0.80: "bonus 1:4",
    1.25: "consolidation 5:4-like",
    4 / 3: "consolidation 4:3-like",
    1.50: "consolidation 3:2-like",
    2.0: "consolidation 2:1",
    3.0: "consolidation 3:1",
    5.0: "consolidation 5:1",
    10.0: "consolidation 10:1",
}


@dataclasses.dataclass(frozen=True)
class DetectionConfig:
    min_abs_return: float = 0.15     # suspect needs at least +/-15%
    large_move: float = 0.25         # unexplained large-move threshold
    ratio_tol: float = 0.03          # relative distance to a factor
    volume_window: int = 20
    volume_min_obs: int = 5


def _nearest_factor(ratio: float) -> tuple[float, str, float]:
    factor, label = min(FACTORS.items(),
                        key=lambda kv: abs(ratio / kv[0] - 1))
    return factor, label, abs(ratio / factor - 1)


def detect_discontinuities(bars: pd.DataFrame,
                           config: DetectionConfig | None = None,
                           ) -> tuple[pd.DataFrame, dict]:
    """bars: long DataFrame with trading_date, isin, symbol, close and
    optionally series, open, volume. One exchange. Returns
    (events, summary). Events are flags only; prices are untouched."""
    cfg = config or DetectionConfig()
    cols = ["trading_date", "isin", "symbol", "series", "prev_date",
            "prev_close", "close", "ratio", "return_pct", "open_gap_pct",
            "volume_ratio_vs_median20", "nearest_factor", "factor_label",
            "factor_deviation_pct", "classification", "adjacent_session"]
    if bars is None or bars.empty:
        return pd.DataFrame(columns=cols), {
            "methodology_version": METHODOLOGY_VERSION, "bars": 0,
            "adjacent_pairs": 0, "suspect_ca_ratio": 0,
            "suspect_ca_strong": 0, "suspect_ca_weak": 0,
            "large_move_unexplained": 0, "nonadjacent_large_moves": 0,
            "suspect_isins": 0, "price_status": "UNADJUSTED"}
    b = bars.copy()
    b["trading_date"] = pd.to_datetime(b["trading_date"]).dt.date
    b = b[(b["close"] > 0)].sort_values(["isin", "trading_date"])
    calendar = sorted(b["trading_date"].unique())
    sess_idx = {d: i for i, d in enumerate(calendar)}
    b["_sess"] = b["trading_date"].map(sess_idx)
    g = b.groupby("isin", sort=False)
    b["prev_close"] = g["close"].shift(1)
    b["prev_date"] = g["trading_date"].shift(1)
    b["prev_sess"] = g["_sess"].shift(1)
    if "volume" in b.columns:
        med = g["volume"].transform(
            lambda s: s.shift(1).rolling(cfg.volume_window,
                                         min_periods=cfg.volume_min_obs)
            .median())
        b["volume_ratio_vs_median20"] = b["volume"] / med
    else:
        b["volume_ratio_vs_median20"] = float("nan")
    b = b[b["prev_close"] > 0].copy()
    b["ratio"] = b["close"] / b["prev_close"]
    b["return_pct"] = (b["ratio"] - 1) * 100
    b["adjacent_session"] = (b["_sess"] - b["prev_sess"]) == 1
    if "open" in b.columns:
        b["open_gap_pct"] = (b["open"] / b["prev_close"] - 1) * 100
    else:
        b["open_gap_pct"] = float("nan")

    adj = b[b["adjacent_session"]]
    big = adj[adj["return_pct"].abs() >= cfg.min_abs_return * 100].copy()
    if len(big):
        nf = big["ratio"].map(_nearest_factor)
        big["nearest_factor"] = [x[0] for x in nf]
        big["factor_label"] = [x[1] for x in nf]
        big["factor_deviation_pct"] = [x[2] * 100 for x in nf]
        big["close_open_pct"] = ((1 + big["return_pct"] / 100)
                                 / (1 + big["open_gap_pct"] / 100)
                                 - 1) * 100
        def _cls(dev, ret, co):
            if dev <= cfg.ratio_tol * 100:
                return ("SUSPECT_CA_STRONG"
                        if pd.notna(co) and abs(co) <= 10.0
                        else "SUSPECT_CA_WEAK")
            return ("LARGE_MOVE_UNEXPLAINED"
                    if abs(ret) >= cfg.large_move * 100 else "LARGE_MOVE")
        big["classification"] = [
            _cls(dev, ret, co) for dev, ret, co in zip(
                big["factor_deviation_pct"], big["return_pct"],
                big["close_open_pct"])]
    nonadj_big = b[(~b["adjacent_session"])
                   & (b["return_pct"].abs() >= cfg.large_move * 100)]
    events = big.reindex(columns=cols) if len(big) else \
        pd.DataFrame(columns=cols)
    events = events.sort_values(["classification", "trading_date", "isin"])
    summary = {
        "methodology_version": METHODOLOGY_VERSION,
        "bars": int(len(bars)),
        "sessions": len(calendar),
        "adjacent_pairs": int(len(adj)),
        "nonadjacent_pairs": int(len(b) - len(adj)),
        "suspect_ca_ratio": int(events["classification"].isin(
            ["SUSPECT_CA_STRONG", "SUSPECT_CA_WEAK"]).sum())
        if len(events) else 0,
        "suspect_ca_strong": int(
            (events["classification"] == "SUSPECT_CA_STRONG").sum())
        if len(events) else 0,
        "suspect_ca_weak": int(
            (events["classification"] == "SUSPECT_CA_WEAK").sum())
        if len(events) else 0,
        "large_move_unexplained": int(
            (events["classification"] == "LARGE_MOVE_UNEXPLAINED").sum())
        if len(events) else 0,
        "large_move_15_25pct_no_factor": int(
            (events["classification"] == "LARGE_MOVE").sum())
        if len(events) else 0,
        "nonadjacent_large_moves": int(len(nonadj_big)),
        "suspect_isins": int(events.loc[events["classification"].isin(
            ["SUSPECT_CA_STRONG", "SUSPECT_CA_WEAK"]), "isin"]
            .nunique()) if len(events) else 0,
        "suspect_strong_isins": int(events.loc[
            events["classification"] == "SUSPECT_CA_STRONG", "isin"]
            .nunique()) if len(events) else 0,
        "price_status": "UNADJUSTED — suspect series unreliable for "
                        "return/RS/breadth until official CA adjustment",
    }
    return events.reset_index(drop=True), summary
