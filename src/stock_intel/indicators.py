"""Technical indicators from OHLCV frames (columns: open, high, low, close, volume).

All functions are causal (value at bar t uses bars <= t only) — safe for
backtests. Short-history symbols return NaN for long EMAs rather than a
fabricated number; callers must surface that.
"""
from __future__ import annotations
import numpy as np
import pandas as pd

def ema(s: pd.Series, span: int) -> pd.Series:
    return s.ewm(span=span, adjust=False, min_periods=span).mean()

def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    d = close.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)

def macd(close: pd.Series, fast=12, slow=26, signal=9) -> pd.DataFrame:
    line = ema(close, fast) - ema(close, slow)
    sig = line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "hist": line - sig})

def atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(),
                    (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()

def vwap(df: pd.DataFrame) -> pd.Series:
    """Session VWAP for intraday frames with a DatetimeIndex (resets daily)."""
    tp = (df["high"] + df["low"] + df["close"]) / 3
    pv = tp * df["volume"]
    day = df.index.normalize() if isinstance(df.index, pd.DatetimeIndex) else 0
    return pv.groupby(day).cumsum() / df["volume"].groupby(day).cumsum()

def pivots(prev_high: float, prev_low: float, prev_close: float) -> dict:
    p = (prev_high + prev_low + prev_close) / 3
    return {"P": p, "R1": 2 * p - prev_low, "S1": 2 * p - prev_high,
            "R2": p + (prev_high - prev_low), "S2": p - (prev_high - prev_low)}

def support_resistance(df: pd.DataFrame, lookback: int = 60) -> dict:
    w = df.tail(lookback)
    return {"support": float(w["low"].min()), "resistance": float(w["high"].max()),
            "swing_low_20": float(df.tail(20)["low"].min()),
            "swing_high_20": float(df.tail(20)["high"].max()),
            "high_52w": float(df.tail(252)["high"].max())}

def relative_volume(df: pd.DataFrame, period: int = 20) -> float:
    avg = df["volume"].tail(period + 1).iloc[:-1].mean()
    return float(df["volume"].iloc[-1] / avg) if avg and not pd.isna(avg) else float("nan")

def relative_strength(stock_close: pd.Series, bench_close: pd.Series,
                      period: int = 63) -> float:
    """Excess return vs benchmark over `period` bars, in percentage points."""
    s = stock_close.dropna(); b = bench_close.dropna()
    if len(s) <= period or len(b) <= period:
        return float("nan")
    return float(((s.iloc[-1] / s.iloc[-1 - period]) - (b.iloc[-1] / b.iloc[-1 - period])) * 100)

def trend_label(df: pd.DataFrame) -> str:
    c = df["close"]
    e20, e50, e200 = ema(c, 20).iloc[-1], ema(c, 50).iloc[-1], ema(c, 200).iloc[-1]
    last = c.iloc[-1]
    if pd.isna(e50):
        return "insufficient history"
    if last > e20 > e50 and (pd.isna(e200) or e50 > e200):
        return "uptrend"
    if last < e20 < e50 and (pd.isna(e200) or e50 < e200):
        return "downtrend"
    return "sideways/mixed"

def snapshot(df: pd.DataFrame, bench_close: pd.Series | None = None) -> dict:
    """Latest-bar indicator snapshot; NaN where history is insufficient."""
    c = df["close"]
    m = macd(c)
    sr = support_resistance(df)
    prev = df.iloc[-2] if len(df) > 1 else df.iloc[-1]
    return {
        "close": float(c.iloc[-1]), "bars": len(df), "trend": trend_label(df),
        "ema20": float(ema(c, 20).iloc[-1]), "ema50": float(ema(c, 50).iloc[-1]),
        "ema100": float(ema(c, 100).iloc[-1]), "ema200": float(ema(c, 200).iloc[-1]),
        "rsi14": float(rsi(c).iloc[-1]),
        "macd_hist": float(m["hist"].iloc[-1]),
        "atr14": float(atr(df).iloc[-1]),
        "rel_volume": relative_volume(df),
        "avg_volume_20": float(df["volume"].tail(20).mean()),
        "rs_vs_bench_pp": relative_strength(c, bench_close) if bench_close is not None else float("nan"),
        **sr, **{f"pivot_{k}": v for k, v in pivots(prev["high"], prev["low"], prev["close"]).items()},
    }
