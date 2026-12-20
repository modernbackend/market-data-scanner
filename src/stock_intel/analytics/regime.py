"""Market regime engine (Phase 3, SHADOW_ONLY).

Composite, explainable classification into BULLISH / BEARISH /
SIDEWAYS / HIGH_VOLATILITY_STRESS from four component scores
(trend, breadth, momentum, volatility), each 0-100 with 50 neutral.

Confidence is derived, never arbitrary:
    confidence = coverage x agreement x freshness
  coverage   = available component weight / total weight
  agreement  = 1 - min(1, stdev(component scores) / 50)
  freshness  = 1.0 if latest input <= 4 calendar days before as_of,
               decaying to 0.5 at 14+ days (stale inputs also warn)
Missing components renormalise the composite weights and are listed
in ``missing_inputs``; a regime computed on partial coverage is
labelled as such and must not be treated as fully validated.

Methodology version is stamped on every result for reproducibility.
No look-ahead: all series truncated at as_of before scoring.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import statistics

import pandas as pd

from .common import (as_series, clip, ema, max_drawdown_pct, pct_return,
                     realised_vol_pct, score_from_return)

METHODOLOGY_VERSION = "regime-v1.0"
DEFAULT_WEIGHTS = {"trend": 30.0, "breadth": 25.0, "momentum": 25.0,
                   "volatility": 20.0}


@dataclasses.dataclass
class RegimeResult:
    regime: str                       # BULLISH|BEARISH|SIDEWAYS|HIGH_VOLATILITY_STRESS|UNAVAILABLE
    confidence: float                 # 0-1, derived (see module docstring)
    composite_score: float | None     # 0-100
    trend_score: float | None
    breadth_score: float | None
    volatility_score: float | None    # high = calm
    momentum_score: float | None
    data_coverage: float              # 0-1 available weight fraction
    missing_inputs: list[str]
    warnings: list[str]
    evidence: list[str]
    as_of: str
    latest_input_date: str | None
    methodology_version: str = METHODOLOGY_VERSION
    benchmark_label: str = ""
    shadow_only: bool = True

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def _trend_score(s: pd.Series, evidence: list[str]) -> float | None:
    if len(s) < 25:
        return None
    last = float(s.iloc[-1])
    parts, weights = [], []
    for span, w in ((20, 1.0), (50, 1.5), (200, 2.0)):
        e = ema(s, span)
        if e:
            dist = (last / e - 1) * 100
            parts.append(clip(50 + 50 * (dist / 5 if abs(dist) < 5
                                         else (1 if dist > 0 else -1))))
            weights.append(w)
            evidence.append(f"benchmark {dist:+.2f}% vs EMA{span}")
    if not parts:
        return None
    return sum(p * w for p, w in zip(parts, weights)) / sum(weights)


def _breadth_score(pct_above_20, pct_above_50, adv_dec_ratio,
                   new_highs, new_lows, evidence) -> float | None:
    parts = []
    if pct_above_50 is not None:
        parts.append(clip(pct_above_50))
        evidence.append(f"{pct_above_50:.1f}% of stocks above 50 EMA")
    if pct_above_20 is not None:
        parts.append(clip(pct_above_20))
        evidence.append(f"{pct_above_20:.1f}% of stocks above 20 EMA")
    if adv_dec_ratio is not None:
        parts.append(clip(50 + 25 * (adv_dec_ratio - 1)))
        evidence.append(f"advance/decline ratio {adv_dec_ratio:.2f}")
    if new_highs is not None and new_lows is not None and \
            (new_highs + new_lows) > 0:
        parts.append(clip(100 * new_highs / (new_highs + new_lows)))
        evidence.append(f"new highs {new_highs} vs new lows {new_lows}")
    return sum(parts) / len(parts) if parts else None


def _volatility_score(s: pd.Series, vix_last: float | None,
                      evidence: list[str]) -> tuple[float | None, bool]:
    """Returns (calm score 0-100, stress flag)."""
    parts, stress = [], False
    rv = realised_vol_pct(s, 20)
    if rv is not None:
        parts.append(clip(50 + (15 - rv) * 2.5))  # 15% vol neutral=50, 35%->0
        evidence.append(f"20-session realised volatility {rv:.1f}% annualised")
        if rv >= 35:
            stress = True
    if vix_last is not None:
        parts.append(clip(50 + (15 - vix_last) * 3.5))  # VIX 15 neutral
        evidence.append(f"India VIX {vix_last:.2f}")
        if vix_last >= 25:
            stress = True
    dd = max_drawdown_pct(s, 63)
    if dd is not None:
        evidence.append(f"63-session max drawdown {dd:.2f}%")
        if dd <= -12:
            stress = True
    return (sum(parts) / len(parts) if parts else None), stress


def classify_regime(*, as_of: _dt.date, benchmark_close=None,
                    benchmark_label: str = "benchmark", vix_close=None,
                    pct_above_ema20: float | None = None,
                    pct_above_ema50: float | None = None,
                    adv_dec_ratio: float | None = None,
                    new_highs: int | None = None,
                    new_lows: int | None = None,
                    sector_median_return_1m: float | None = None,
                    weights: dict | None = None) -> RegimeResult:
    w = dict(DEFAULT_WEIGHTS)
    if weights:
        w.update(weights)
    bench = as_series(benchmark_close, as_of)
    vix = as_series(vix_close, as_of)
    evidence: list[str] = []
    missing: list[str] = []
    warnings: list[str] = []

    trend = _trend_score(bench, evidence) if len(bench) else None
    if trend is None:
        missing.append("benchmark_trend")
    breadth = _breadth_score(pct_above_ema20, pct_above_ema50,
                             adv_dec_ratio, new_highs, new_lows, evidence)
    if breadth is None:
        missing.append("breadth")
    mom_parts = []
    for sessions, scale, label in ((21, 6, "1m"), (63, 12, "3m")):
        r = pct_return(bench, sessions)
        if r is not None:
            mom_parts.append(score_from_return(r, scale))
            evidence.append(f"benchmark {label} return {r:+.2f}%")
    if sector_median_return_1m is not None:
        mom_parts.append(score_from_return(sector_median_return_1m, 6))
        evidence.append(f"sector median 1m return {sector_median_return_1m:+.2f}%")
    momentum = sum(mom_parts) / len(mom_parts) if mom_parts else None
    if momentum is None:
        missing.append("momentum")
    vix_last = float(vix.iloc[-1]) if len(vix) else None
    if vix_last is None:
        missing.append("india_vix")
    volatility, stress = _volatility_score(bench, vix_last, evidence)
    if volatility is None:
        missing.append("volatility")

    scores = {"trend": trend, "breadth": breadth, "momentum": momentum,
              "volatility": volatility}
    available = {k: v for k, v in scores.items() if v is not None}
    total_w = sum(w.values())
    coverage = sum(w[k] for k in available) / total_w if total_w else 0.0
    latest = bench.index[-1] if len(bench) else None
    if not available:
        return RegimeResult(
            regime="UNAVAILABLE", confidence=0.0, composite_score=None,
            trend_score=None, breadth_score=None, volatility_score=None,
            momentum_score=None, data_coverage=0.0, missing_inputs=missing,
            warnings=["no regime inputs available; classification refused"],
            evidence=evidence, as_of=as_of.isoformat(),
            latest_input_date=str(latest) if latest else None,
            benchmark_label=benchmark_label)
    composite = sum(scores[k] * w[k] for k in available) / \
        sum(w[k] for k in available)
    if coverage < 1.0:
        warnings.append(
            f"partial coverage {coverage:.0%} of component weight; "
            f"missing: {', '.join(missing)} — not fully validated")
    # Freshness factor.
    freshness = 1.0
    if latest is not None:
        age = (as_of - latest).days
        if age > 4:
            freshness = max(0.5, 1.0 - (age - 4) * 0.05)
            warnings.append(f"latest benchmark input {age} days before "
                            f"as_of (stale); confidence reduced")
    vals = list(available.values())
    agreement = 1.0 - min(1.0, (statistics.pstdev(vals) / 50.0)
                          if len(vals) > 1 else 0.0)
    if len(vals) > 1 and max(vals) - min(vals) >= 40:
        warnings.append("contradictory components: score spread "
                        f"{max(vals) - min(vals):.0f} points")
    confidence = round(coverage * agreement * freshness, 3)

    if stress:
        regime = "HIGH_VOLATILITY_STRESS"
        evidence.append("stress condition met (realised vol>=35% or "
                        "VIX>=25 or 63-session drawdown<=-12%)")
    elif composite >= 60:
        regime = "BULLISH"
    elif composite <= 40:
        regime = "BEARISH"
    else:
        regime = "SIDEWAYS"
    return RegimeResult(
        regime=regime, confidence=confidence,
        composite_score=round(composite, 2),
        trend_score=round(trend, 2) if trend is not None else None,
        breadth_score=round(breadth, 2) if breadth is not None else None,
        volatility_score=round(volatility, 2) if volatility is not None else None,
        momentum_score=round(momentum, 2) if momentum is not None else None,
        data_coverage=round(coverage, 3), missing_inputs=missing,
        warnings=warnings, evidence=evidence, as_of=as_of.isoformat(),
        latest_input_date=str(latest) if latest else None,
        benchmark_label=benchmark_label)
