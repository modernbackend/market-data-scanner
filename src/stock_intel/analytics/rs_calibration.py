"""Relative-strength score calibration (Phase 3.1, SHADOW_ONLY).

Versioning contract
-------------------
* ``relative-strength-v1.0`` (Phase 3, ``relative_strength.py``) is the
  historical methodology. It is imported and reused here for
  comparison; its scores, classifications and stored snapshots are
  NOT rewritten by this module.
* The cross-sectional variants below are a NEW candidate methodology,
  ``relative-strength-v2.0-candidate``. They are **not** the default
  anywhere: ``DEFAULT_METHODOLOGY_VERSION`` still points at v1.0 and
  no live/shadow caller is switched by importing this module.
  Promoting the candidate requires an explicit version decision
  (see docs/reports/phase3.1-relative-strength-calibration.md).
* ``leader-classification-v2.0-candidate`` similarly sits alongside
  the v1.0 classifier; the v1.0 rule remains available unchanged.

No look-ahead: every function here operates on ONE point-in-time
cross-section supplied by the caller (features computed from bars
with trading_date <= as_of). Cross-sectional statistics (percentiles,
means, medians, winsorisation quantiles) use only that same-date
cross-section. Forward outcomes must never be passed in as features.

Prices behind the features are UNADJUSTED (corporate actions not
ingested); extreme RS inputs may be split/bonus artefacts. The
benchmark behind RS inputs is the labelled BSE A/B-group equal-weight
proxy from ``snapshot.py`` — never a NIFTY index. Sector-relative RS
is UNAVAILABLE (no sector history) and is not approximated here.
"""
from __future__ import annotations

import dataclasses
import math

import numpy as np
import pandas as pd

from .common import PERIODS, clip
from . import relative_strength as _rs_v1

V1_METHODOLOGY_VERSION = _rs_v1.METHODOLOGY_VERSION  # relative-strength-v1.0
CANDIDATE_METHODOLOGY_VERSION = "relative-strength-v2.0-candidate"
LEADER_V2_VERSION = "leader-classification-v2.0-candidate"
# Explicit: candidate is NOT silently switched on as the default.
DEFAULT_METHODOLOGY_VERSION = V1_METHODOLOGY_VERSION

# Same component weights as v1.0 _score (renormalised on available),
# so variant comparisons isolate the RS transform, not the weights.
HORIZON_WEIGHTS = {"1m": 25.0, "3m": 35.0, "6m": 25.0, "12m": 15.0}
ACCEL_WEIGHT = 15.0
TREND_WEIGHT = 10.0
DIST_HIGH_WEIGHT = 10.0
TOTAL_WEIGHT = (sum(HORIZON_WEIGHTS.values()) + ACCEL_WEIGHT
                + TREND_WEIGHT + DIST_HIGH_WEIGHT)  # 135

# v1.0 tanh scales (pp of RS); also the basis for fixed-cap winsorising.
TANH_SCALES = {"1m": 8.0, "3m": 15.0, "6m": 25.0, "12m": 40.0}
ACCEL_SCALE = 6.0

VARIANTS = ("weighted_tanh_v1", "percentile", "zscore_clipped",
            "robust_mad", "volatility_adjusted_robust")
WINSORISE_METHODS = ("none", "quantile", "fixed_cap")

_RS_COLS = {p: f"rs_{p}" for p in PERIODS if p in HORIZON_WEIGHTS}


# ---------------------------------------------------------------- winsorise
def winsorise_series(s: pd.Series, *, method: str = "quantile",
                     lower_q: float = 0.01, upper_q: float = 0.99,
                     cap: float | None = None) -> pd.Series:
    """Clip one cross-sectional series. Quantiles come from this same
    cross-section only (point-in-time safe at a formation date)."""
    if method == "none":
        return s.astype(float).copy()
    x = pd.to_numeric(s, errors="coerce").astype(float)
    if method == "quantile":
        if not (0.0 <= lower_q < upper_q <= 1.0):
            raise ValueError("need 0 <= lower_q < upper_q <= 1")
        lo, hi = x.quantile(lower_q), x.quantile(upper_q)
        if pd.isna(lo) or pd.isna(hi):
            return x
        return x.clip(lower=lo, upper=hi)
    if method == "fixed_cap":
        if cap is None or cap <= 0:
            raise ValueError("fixed_cap needs a positive cap (pp)")
        return x.clip(lower=-cap, upper=cap)
    raise ValueError(f"unknown winsorise method {method!r}; "
                     f"expected one of {WINSORISE_METHODS}")


def winsorise_frame(df: pd.DataFrame, *, method: str = "quantile",
                    lower_q: float = 0.01, upper_q: float = 0.99,
                    cap_multiple: float = 3.0) -> pd.DataFrame:
    """Winsorise RS/acceleration inputs of a feature cross-section.

    fixed_cap caps each horizon at ``cap_multiple`` x its v1.0 tanh
    scale (default 3x: 1m ±24pp, 3m ±45pp, 6m ±75pp, 12m ±120pp,
    acceleration ±18pp)."""
    out = df.copy()
    for period, col in _RS_COLS.items():
        if col in out:
            out[col] = winsorise_series(
                out[col], method=method, lower_q=lower_q, upper_q=upper_q,
                cap=cap_multiple * TANH_SCALES[period])
    if "rs_acceleration" in out:
        out["rs_acceleration"] = winsorise_series(
            out["rs_acceleration"], method=method, lower_q=lower_q,
            upper_q=upper_q, cap=cap_multiple * ACCEL_SCALE)
    return out


# ---------------------------------------------------------------- transforms
def _percentile(x: pd.Series) -> pd.Series:
    return x.rank(pct=True, method="average") * 100.0


def _zscore_clipped(x: pd.Series, clip_z: float = 3.0) -> pd.Series:
    sd = x.std(ddof=0)
    if not sd or pd.isna(sd):
        return pd.Series(np.where(x.notna(), 50.0, np.nan), index=x.index)
    z = ((x - x.mean()) / sd).clip(-clip_z, clip_z)
    return 50.0 + 50.0 * z / clip_z


def _robust_mad(x: pd.Series, clip_z: float = 3.0) -> pd.Series:
    med = x.median()
    mad = (x - med).abs().median()
    scale = 1.4826 * mad if mad and not pd.isna(mad) else np.nan
    if not scale or pd.isna(scale):  # fall back to IQR, then std
        iqr = x.quantile(0.75) - x.quantile(0.25)
        scale = iqr / 1.349 if iqr and not pd.isna(iqr) else x.std(ddof=0)
    if not scale or pd.isna(scale):
        return pd.Series(np.where(x.notna(), 50.0, np.nan), index=x.index)
    z = ((x - med) / scale).clip(-clip_z, clip_z)
    return 50.0 + 50.0 * z / clip_z


def _vol_adjusted(df: pd.DataFrame, col: str, sessions: int) -> pd.Series:
    """RS pp divided by expected move over the horizon:
    annualised vol % x sqrt(sessions/252). Vol floored at 10% p.a. so
    stale/illiquid near-zero-vol series cannot explode the ratio.
    Missing vol -> NaN (component drops out; coverage discloses it)."""
    vol = pd.to_numeric(df.get("realised_vol_pct"), errors="coerce")
    denom = vol.clip(lower=10.0) * math.sqrt(sessions / 252.0)
    return pd.to_numeric(df[col], errors="coerce") / denom.replace(0, np.nan)


def score_cross_section(df: pd.DataFrame, *, variant: str,
                        winsorise: str = "none", lower_q: float = 0.01,
                        upper_q: float = 0.99,
                        cap_multiple: float = 3.0) -> pd.DataFrame:
    """Score one point-in-time feature cross-section 0-100.

    Expected columns (missing column = component unavailable):
    rs_1m/rs_3m/rs_6m/rs_12m (pp vs labelled proxy benchmark),
    rs_acceleration, above_ema50 (bool), distance_from_52w_high_pct,
    realised_vol_pct (annualised, for volatility_adjusted_robust).

    weighted_tanh_v1 delegates to the Phase 3 v1.0 _score unchanged
    (winsorisation, if requested, is applied to inputs first and is
    then a v1.0-inputs experiment, not v1.0 itself). Other variants
    transform each RS horizon cross-sectionally, then apply the same
    weights; trend/distance components are identical across variants.
    Returns a copy with score, score_coverage (available weight /
    135), rs_horizons_available, variant, methodology_version."""
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant {variant!r}; expected {VARIANTS}")
    if winsorise not in WINSORISE_METHODS:
        raise ValueError(f"unknown winsorise {winsorise!r}")
    work = winsorise_frame(df, method=winsorise, lower_q=lower_q,
                           upper_q=upper_q, cap_multiple=cap_multiple)
    n = len(work)
    num = pd.Series(0.0, index=work.index)
    den = pd.Series(0.0, index=work.index)
    horizons_available = pd.Series(0, index=work.index)

    def add(component: pd.Series, weight: float):
        nonlocal num, den
        ok = component.notna()
        num = num + component.fillna(0.0) * weight
        den = den + ok.astype(float) * weight

    if variant == "weighted_tanh_v1":
        scores, cover = [], []
        for _, row in work.iterrows():
            rs = {p: (None if pd.isna(row.get(_RS_COLS[p]))
                      else float(row[_RS_COLS[p]])) for p in HORIZON_WEIGHTS}
            accel = row.get("rs_acceleration")
            above50 = row.get("above_ema50")
            dist = row.get("distance_from_52w_high_pct")
            scores.append(_rs_v1._score(
                rs,
                None if accel is None or pd.isna(accel) else float(accel),
                None if above50 is None or pd.isna(above50) else bool(above50),
                None if dist is None or pd.isna(dist) else float(dist)))
            w = sum(HORIZON_WEIGHTS[p] for p in HORIZON_WEIGHTS
                    if rs[p] is not None)
            w += ACCEL_WEIGHT if accel is not None and not pd.isna(accel) else 0
            w += TREND_WEIGHT if above50 is not None and not pd.isna(above50) else 0
            w += DIST_HIGH_WEIGHT if dist is not None and not pd.isna(dist) else 0
            cover.append(w / TOTAL_WEIGHT)
        out = df.copy()
        out["score"] = scores
        out["score_coverage"] = cover
        out["rs_horizons_available"] = [
            int(sum(pd.notna(row.get(c)) for c in _RS_COLS.values()))
            for _, row in work.iterrows()]
    else:
        for period, weight in HORIZON_WEIGHTS.items():
            col = _RS_COLS[period]
            if col not in work:
                continue
            x = pd.to_numeric(work[col], errors="coerce")
            horizons_available += x.notna().astype(int)
            if variant == "percentile":
                comp = _percentile(x)
            elif variant == "zscore_clipped":
                comp = _zscore_clipped(x)
            elif variant == "robust_mad":
                comp = _robust_mad(x)
            else:  # volatility_adjusted_robust
                comp = _robust_mad(_vol_adjusted(work, col, PERIODS[period]))
            add(comp, weight)
        if "rs_acceleration" in work:
            x = pd.to_numeric(work["rs_acceleration"], errors="coerce")
            if variant == "percentile":
                comp = _percentile(x)
            elif variant == "zscore_clipped":
                comp = _zscore_clipped(x)
            elif variant == "robust_mad":
                comp = _robust_mad(x)
            else:
                comp = _robust_mad(_vol_adjusted(work, "rs_acceleration",
                                                 PERIODS["1m"]))
            add(comp, ACCEL_WEIGHT)
        if "above_ema50" in work:
            above = work["above_ema50"]
            comp = pd.Series(np.where(above.isna(), np.nan,
                                      np.where(above.astype(bool), 75.0, 25.0)),
                             index=work.index, dtype=float)
            add(comp, TREND_WEIGHT)
        if "distance_from_52w_high_pct" in work:
            dist = pd.to_numeric(work["distance_from_52w_high_pct"],
                                 errors="coerce")
            add((100.0 + dist * 2.0).clip(0.0, 100.0), DIST_HIGH_WEIGHT)
        out = df.copy()
        out["score"] = np.where(den > 0, num / den.replace(0, np.nan), 0.0)
        out["score_coverage"] = den / TOTAL_WEIGHT
        out["rs_horizons_available"] = horizons_available
    out["variant"] = variant
    out["winsorise"] = winsorise
    out["methodology_version"] = (
        V1_METHODOLOGY_VERSION if variant == "weighted_tanh_v1"
        and winsorise == "none" else CANDIDATE_METHODOLOGY_VERSION)
    assert len(out) == n
    return out


def score_concentration(scores) -> dict:
    """Distribution summary used to audit score bunching (e.g. 95-98)."""
    s = pd.Series(scores, dtype=float).dropna()
    if s.empty:
        return {"n": 0}
    q = s.quantile([0.5, 0.75, 0.9, 0.95, 0.99])
    return {
        "n": int(len(s)), "mean": round(float(s.mean()), 2),
        "median": round(float(q.iloc[0]), 2),
        "p75": round(float(q.iloc[1]), 2), "p90": round(float(q.iloc[2]), 2),
        "p95": round(float(q.iloc[3]), 2), "p99": round(float(q.iloc[4]), 2),
        "max": round(float(s.max()), 2),
        "pct_ge_90": round(float((s >= 90).mean() * 100), 2),
        "pct_ge_95": round(float((s >= 95).mean() * 100), 2),
        "top30_min": round(float(s.nlargest(min(30, len(s))).min()), 2),
        "top30_range": round(float(s.nlargest(min(30, len(s))).max()
                                   - s.nlargest(min(30, len(s))).min()), 2),
    }


# ---------------------------------------------------------------- leaders
def classify_leader_v1(*, score: float, rs: dict, accel,
                       above_ema50, dist_high) -> str:
    """Phase 3 v1.0 classifier, reused unchanged for comparison."""
    return _rs_v1._classify(score, rs, accel, above_ema50, dist_high)


@dataclasses.dataclass(frozen=True)
class LeaderV2Config:
    """Tightened confirmed-leader evidence (candidate; see leader
    validation report). Trend + liquidity + structure must ALL hold;
    a high score alone never confirms."""
    # Defaults are the evidence-supported tightening from the leader
    # validation replay (15 formations, 2026-06-09..2026-09-17):
    # material intermediate RS + higher score + complete evidence.
    # Gates on above-EMA20 / relative-volume>=0.7 / acceleration>=-5 /
    # RS-1m>=-5 were TESTED and REJECTED: the v1-confirmed stocks they
    # excluded outperformed those they kept (pullback/decelerating
    # leaders beat extended ones in this sample). They remain
    # available as opt-in config, defaulting to off/None.
    min_score: float = 75.0
    min_rs_3m_pp: float = 10.0       # intermediate RS materially positive
    min_rs_6m_pp: float = 0.0        # longer RS not negative
    min_rs_1m_pp: float | None = None
    min_accel_pp: float | None = None
    max_dist_from_high_pct: float = -10.0
    min_relative_volume: float | None = None
    min_sessions: int = 126          # 6m evidence must exist
    require_above_ema20: bool = False
    require_above_ema50: bool = True
    require_liquidity: bool = True


def classify_leader_v2(*, score: float, rs: dict, accel, above_ema20,
                       above_ema50, dist_high, relative_volume,
                       liquidity_eligible: bool, sessions: int,
                       config: LeaderV2Config | None = None) -> str:
    """Candidate tightened classifier (leader-classification-v2.0-
    candidate). Hard guard, tested: improving short-term RS with
    negative intermediate (3m) or 6m RS can be at most EMERGING
    LEADER, never CONFIRMED — regardless of score. Missing 3m/6m
    evidence also cannot confirm (v1.0 renormalisation let missing-
    horizon stocks score 95+; they are capped at NEUTRAL/EMERGING)."""
    cfg = config or LeaderV2Config()
    rs1, rs3, rs6 = rs.get("1m"), rs.get("3m"), rs.get("6m")
    if score < 40 or (rs3 is not None and rs3 < -10):
        return "WEAK"
    confirmed = (
        score >= cfg.min_score
        and rs3 is not None and rs3 >= cfg.min_rs_3m_pp
        and rs6 is not None and rs6 > cfg.min_rs_6m_pp
        and (cfg.min_rs_1m_pp is None
             or (rs1 is not None and rs1 >= cfg.min_rs_1m_pp))
        and (cfg.min_accel_pp is None
             or (accel is not None and accel >= cfg.min_accel_pp))
        and (above_ema50 or not cfg.require_above_ema50)
        and (above_ema20 or not cfg.require_above_ema20)
        and dist_high is not None and dist_high >= cfg.max_dist_from_high_pct
        and (cfg.min_relative_volume is None
             or (relative_volume is not None
                 and relative_volume >= cfg.min_relative_volume))
        and (liquidity_eligible or not cfg.require_liquidity)
        and sessions >= cfg.min_sessions)
    if confirmed:
        return "CONFIRMED LEADER"
    if (score >= 70 and rs3 is not None and rs3 > 0
            and liquidity_eligible and sessions >= 63):
        return "STRONG LEADER"
    emerging = (rs1 is not None and rs1 > 0 and accel is not None
                and accel > 0 and score >= 55)
    if emerging:
        return "EMERGING LEADER"
    return "NEUTRAL"


# ---------------------------------------------------------------- walk-forward
def walk_forward_splits(*, n_sessions: int, min_history: int,
                        horizon: int, step: int = 5,
                        last_formation: int | None = None) -> list[tuple[int, int]]:
    """(formation_idx, forward_end_idx) pairs with formation >=
    min_history and forward_end = formation + horizon < n_sessions.
    Features at formation may use sessions <= formation only; the
    forward window is (formation, forward_end]. No overlap of the
    formation feature window with the future is possible by
    construction; overlapping forward windows across formations are
    the caller's to disclose (use step >= horizon for non-overlapping
    sensitivity)."""
    if horizon <= 0 or step <= 0 or min_history < 0:
        raise ValueError("horizon/step must be positive")
    end_cap = n_sessions - 1 - horizon
    if last_formation is not None:
        end_cap = min(end_cap, last_formation)
    return [(t, t + horizon) for t in range(min_history, end_cap + 1, step)]
