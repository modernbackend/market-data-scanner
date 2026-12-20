"""Sector rotation engine (Phase 3, SHADOW_ONLY).

Scores sector indices 0-100 with configurable weights (initial:
RS vs benchmark 25, 1m momentum 20, 3m momentum 15, trend quality 15,
momentum acceleration 10, sector breadth 10, volume confirmation 5).
These weights are a starting hypothesis, versioned below, NOT claimed
optimal; validation against outcomes is Phase 5+ work.

If no real sector index history is supplied the engine returns
status UNAVAILABLE with no rankings — sector rankings are never
fabricated. Constituent membership, when supplied, must be
point-in-time; applying today's membership to history is disclosed
via ``membership_note`` by the caller and flagged in output.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

import pandas as pd

from .common import PERIODS, as_series, clip, ema, pct_return, score_from_return

METHODOLOGY_VERSION = "sector-rotation-v1.0"
DEFAULT_WEIGHTS = {"relative_strength": 25.0, "momentum_1m": 20.0,
                   "momentum_3m": 15.0, "trend_quality": 15.0,
                   "acceleration": 10.0, "breadth": 10.0, "volume": 5.0}

# Official NSE sector indices this engine is designed to consume once
# index history is ingested (names as published in ind_close_all).
EXPECTED_SECTORS = [
    "NIFTY BANK", "NIFTY FINANCIAL SERVICES", "NIFTY IT", "NIFTY AUTO",
    "NIFTY PHARMA", "NIFTY HEALTHCARE INDEX", "NIFTY FMCG", "NIFTY METAL",
    "NIFTY REALTY", "NIFTY ENERGY", "NIFTY INFRASTRUCTURE",
    "NIFTY PSU BANK", "NIFTY PRIVATE BANK", "NIFTY MEDIA",
    "NIFTY CONSUMER DURABLES", "NIFTY OIL & GAS",
]


@dataclasses.dataclass
class SectorScore:
    sector: str
    score: float | None
    classification: str          # LEADING|IMPROVING|NEUTRAL|WEAKENING|LAGGING|UNAVAILABLE
    returns_pct: dict            # period -> % or None
    rs_vs_benchmark_3m: float | None
    acceleration: float | None   # 1m return minus (3m return / 3), pp
    breadth_pct_above_ema50: float | None
    data_coverage: float
    leading_stocks: list
    evidence: list[str]

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def _classify(score: float, acceleration: float | None) -> str:
    accel = acceleration or 0.0
    if score >= 70:
        return "LEADING"
    if score >= 55 and accel > 0:
        return "IMPROVING"
    if score >= 55:
        return "NEUTRAL"
    if score >= 45:
        return "IMPROVING" if accel > 1.0 else "NEUTRAL"
    if score >= 35:
        return "WEAKENING"
    return "LAGGING"


def score_sectors(*, as_of: _dt.date, sector_closes: dict | None,
                  benchmark_close=None, benchmark_label: str = "benchmark",
                  breadth: dict | None = None,
                  relative_volume: dict | None = None,
                  leading_stocks: dict | None = None,
                  weights: dict | None = None,
                  membership_note: str = "") -> dict:
    """sector_closes: {sector_name: Series/dict of closes}. Empty/None
    -> UNAVAILABLE result with no fabricated rankings."""
    w = dict(DEFAULT_WEIGHTS)
    if weights:
        w.update(weights)
    if not sector_closes:
        return {"status": "UNAVAILABLE", "as_of": as_of.isoformat(),
                "methodology_version": METHODOLOGY_VERSION,
                "benchmark_label": benchmark_label, "sectors": [],
                "top_leading": [], "top_improving": [], "weakest": [],
                "warnings": ["no sector index history ingested; sector "
                             "rotation UNAVAILABLE, rankings not fabricated"],
                "membership_note": membership_note, "shadow_only": True}
    bench = as_series(benchmark_close, as_of)
    bench_3m = pct_return(bench, PERIODS["3m"])
    breadth = breadth or {}
    relative_volume = relative_volume or {}
    leading_stocks = leading_stocks or {}
    results: list[SectorScore] = []
    for sector, closes in sorted(sector_closes.items()):
        s = as_series(closes, as_of)
        evidence: list[str] = []
        rets = {p: pct_return(s, n) for p, n in PERIODS.items()}
        rs3 = (rets["3m"] - bench_3m) if (rets["3m"] is not None
                                           and bench_3m is not None) else None
        accel = (rets["1m"] - rets["3m"] / 3) if (
            rets["1m"] is not None and rets["3m"] is not None) else None
        factors: dict[str, float | None] = {}
        factors["relative_strength"] = score_from_return(rs3, 8)
        factors["momentum_1m"] = score_from_return(rets["1m"], 6)
        factors["momentum_3m"] = score_from_return(rets["3m"], 12)
        e50, e200 = ema(s, 50), ema(s, 200)
        if len(s) and e50:
            last = float(s.iloc[-1])
            tq = clip(50 + 50 * max(-1, min(1, (last / e50 - 1) * 100 / 5)))
            if e200:
                tq = 0.5 * tq + 0.5 * clip(
                    50 + 50 * max(-1, min(1, (last / e200 - 1) * 100 / 8)))
            factors["trend_quality"] = tq
        else:
            factors["trend_quality"] = None
        factors["acceleration"] = score_from_return(accel, 4)
        b = breadth.get(sector)
        factors["breadth"] = clip(b) if b is not None else None
        rv = relative_volume.get(sector)
        factors["volume"] = clip(50 + 25 * (rv - 1)) if rv is not None else None
        avail = {k: v for k, v in factors.items() if v is not None}
        coverage = sum(w[k] for k in avail) / sum(w.values())
        score = (sum(avail[k] * w[k] for k in avail) /
                 sum(w[k] for k in avail)) if avail else None
        if rets["1m"] is not None:
            evidence.append(f"1m {rets['1m']:+.2f}%, 3m "
                            f"{rets['3m']:+.2f}%" if rets["3m"] is not None
                            else f"1m {rets['1m']:+.2f}%")
        if rs3 is not None:
            evidence.append(f"RS vs {benchmark_label} (3m) {rs3:+.2f}pp")
        if accel is not None:
            evidence.append(f"momentum acceleration {accel:+.2f}pp")
        if coverage < 1:
            evidence.append(f"factor coverage {coverage:.0%} "
                            f"(missing: {', '.join(k for k in factors if factors[k] is None)})")
        results.append(SectorScore(
            sector=sector,
            score=round(score, 2) if score is not None else None,
            classification=_classify(score, accel) if score is not None
            else "UNAVAILABLE",
            returns_pct={k: (round(v, 2) if v is not None else None)
                         for k, v in rets.items()},
            rs_vs_benchmark_3m=round(rs3, 2) if rs3 is not None else None,
            acceleration=round(accel, 2) if accel is not None else None,
            breadth_pct_above_ema50=b,
            data_coverage=round(coverage, 3),
            leading_stocks=leading_stocks.get(sector, []),
            evidence=evidence))
    ranked = sorted([r for r in results if r.score is not None],
                    key=lambda r: -r.score)
    return {
        "status": "OK" if ranked else "UNAVAILABLE",
        "as_of": as_of.isoformat(),
        "methodology_version": METHODOLOGY_VERSION,
        "benchmark_label": benchmark_label,
        "weights": w,
        "sectors": [r.to_dict() for r in ranked],
        "top_leading": [r.sector for r in ranked
                        if r.classification == "LEADING"][:5],
        "top_improving": [r.sector for r in ranked
                          if r.classification == "IMPROVING"][:5],
        "weakest": [r.sector for r in ranked[-5:]][::-1],
        "warnings": ([membership_note] if membership_note else []),
        "membership_note": membership_note,
        "shadow_only": True,
    }
