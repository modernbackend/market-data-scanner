"""Shared helpers for Phase 3 analytics (SHADOW_ONLY).

All calculations are point-in-time: series are truncated at ``as_of``
before any statistic is computed, so replaying a historical date can
never see future bars (no look-ahead). Prices are UNADJUSTED unless a
caller supplies adjusted series and says so — corporate-action
adjustment is not silently applied anywhere in this system.
"""
from __future__ import annotations

import datetime as _dt
import math

import pandas as pd

PERIODS = {"1w": 5, "1m": 21, "3m": 63, "6m": 126, "12m": 252}


def clip(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def as_series(closes, as_of: _dt.date | None = None) -> pd.Series:
    """Coerce dict/Series/list-of-(date,close) into a date-indexed float
    Series truncated at as_of (inclusive)."""
    if closes is None:
        return pd.Series(dtype=float)
    if isinstance(closes, pd.Series):
        s = closes.copy()
    elif isinstance(closes, dict):
        s = pd.Series(closes)
    else:
        s = pd.Series({d: c for d, c in closes})
    s.index = pd.to_datetime(s.index).date
    s = pd.to_numeric(s, errors="coerce").dropna().sort_index()
    s = s[~pd.Index(s.index).duplicated(keep="last")]
    if as_of is not None:
        s = s[[d <= as_of for d in s.index]]
    return s


def pct_return(s: pd.Series, sessions: int) -> float | None:
    """Return over `sessions` trading sessions, %; None if insufficient."""
    if len(s) <= sessions or s.iloc[-sessions - 1] == 0:
        return None
    return float((s.iloc[-1] / s.iloc[-sessions - 1] - 1) * 100)


def ema(s: pd.Series, span: int) -> float | None:
    if len(s) < max(5, span // 2):
        return None
    return float(s.ewm(span=span, adjust=False).mean().iloc[-1])


def realised_vol_pct(s: pd.Series, sessions: int = 20) -> float | None:
    """Annualised realised volatility % from daily log returns."""
    if len(s) <= sessions:
        return None
    rets = s.iloc[-sessions - 1:].pct_change().dropna()
    if len(rets) < 5:
        return None
    return float(rets.std() * math.sqrt(252) * 100)


def max_drawdown_pct(s: pd.Series, sessions: int = 63) -> float | None:
    if len(s) < 10:
        return None
    w = s.iloc[-sessions:]
    peak = w.cummax()
    return float(((w / peak) - 1).min() * 100)


def score_from_return(ret_pct: float | None, scale: float = 10.0) -> float | None:
    """Map a % return to 0-100 (50 = flat) with tanh saturation."""
    if ret_pct is None:
        return None
    return clip(50 + 50 * math.tanh(ret_pct / scale))
