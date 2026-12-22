"""Ranking engine. Weights (profile): consensus 20, trend 20, momentum 15,
relative volume 15, relative strength 10, fundamentals 10, news 10.

Each component is normalised 0–100. Missing component -> EXCLUDED and the
score is renormalised over covered weights only; coverage % is recorded and
shown, so thin data is visible, never silently neutral-filled. Fundamentals
and news are UNAVAILABLE until a real source supplies them (Phase 1): their
components stay empty with an explicit status, contributing nothing. Anti-double-counting: consensus uses
category breadth over raw count; trend (EMA structure) and momentum (RSI/
MACD) are deliberately different inputs; fundamentals/news are slow-moving
and capped at 10 each.
"""
from __future__ import annotations
import math
import pandas as pd
from .aggregate import consensus_score

def _clip(x, lo=0, hi=100):
    return float(min(hi, max(lo, x))) if x is not None and not (isinstance(x, float) and math.isnan(x)) else None

def trend_score(snap: dict) -> float | None:
    if not snap or snap.get("trend") in (None, "insufficient history"):
        return None
    base = {"uptrend": 85, "sideways/mixed": 50, "downtrend": 15}.get(snap["trend"])
    if base is None:
        return None
    return _clip(base)

def momentum_score(snap: dict) -> float | None:
    if not snap:
        return None
    r = snap.get("rsi14")
    if r is None or (isinstance(r, float) and math.isnan(r)):
        return None
    # Peak score in the strong-but-not-extended 55–70 band; fade above 75.
    if r < 40: s = 25
    elif r < 55: s = 55
    elif r <= 70: s = 85
    elif r <= 78: s = 60
    else: s = 35
    mh = snap.get("macd_hist")
    if mh is not None and not (isinstance(mh, float) and math.isnan(mh)) and mh > 0:
        s += 10
    return _clip(s)

def relvol_score(snap: dict) -> float | None:
    rv = (snap or {}).get("rel_volume")
    if rv is None or (isinstance(rv, float) and math.isnan(rv)):
        return None
    return _clip(30 + 35 * min(rv, 2.0))  # 0.57x->50, 1x->65, 2x+->100

def rs_score(snap: dict) -> float | None:
    rs = (snap or {}).get("rs_vs_bench_pp")
    if rs is None or (isinstance(rs, float) and math.isnan(rs)):
        return None
    return _clip(50 + 2.5 * rs)  # +20pp vs bench -> 100

def rank(agg: pd.DataFrame, profile: dict, snapshots: dict[str, dict] | None = None,
         fundamentals: dict[str, float] | None = None,
         news: dict[str, float] | None = None) -> pd.DataFrame:
    """fundamentals/news: optional {symbol: 0-100} from research step."""
    w = profile["ranking_weights"]
    assert sum(w.values()) == 100, f"weights must sum to 100, got {sum(w.values())}"
    snapshots = snapshots or {}
    freq_col = ("weighted_scanner_count" if "weighted_scanner_count" in agg
                else "scanner_count")
    max_sc = float(agg[freq_col].max()) if len(agg) else 0.0
    max_cat = int(agg["category_breadth"].max()) if len(agg) else 0
    rows = []
    for _, r in agg.iterrows():
        snap = snapshots.get(r["symbol"], {})
        comp = {
            "consensus": consensus_score(r, max_sc, max_cat),
            "trend": trend_score(snap),
            "momentum": momentum_score(snap),
            "relative_volume": relvol_score(snap),
            "relative_strength": rs_score(snap),
            "fundamentals": _clip((fundamentals or {}).get(r["symbol"])),
            "news": _clip((news or {}).get(r["symbol"])),
        }
        covered = sum(w[k] for k, v in comp.items() if v is not None)
        # Renormalise over covered weights only (explicit, coverage shown).
        score = (sum(w[k] * v for k, v in comp.items() if v is not None) / covered
                 if covered else 0.0)
        rows.append({**r.to_dict(), **{f"score_{k}": v for k, v in comp.items()},
                     "fundamentals_status": ("AVAILABLE" if comp["fundamentals"] is not None
                                             else "UNAVAILABLE"),
                     "news_status": ("AVAILABLE" if comp["news"] is not None
                                     else "UNAVAILABLE"),
                     "total_score": round(score, 1), "score_coverage_pct": covered})
    out = pd.DataFrame(rows)
    # Uniform eligibility gates are a hard gate for the top of the list:
    # non-tradable rows (illiquid, penny, thin history, suspended)
    # rank below every tradable row regardless of score. They stay visible
    # with flags rather than being silently dropped.
    sort_cols = (["tradable"] if "tradable" in out else []) + \
        ["total_score", "category_breadth", "scanner_count"]
    out = out.sort_values(sort_cols, ascending=False).reset_index(drop=True)
    out.insert(0, "rank", range(1, len(out) + 1))
    return out
