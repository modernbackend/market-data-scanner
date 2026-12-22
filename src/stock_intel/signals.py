"""Conditional signal generation. WAIT/AVOID are first-class outcomes;
a signal is never forced. R:R gate (decided 21 Dec 2026): passes iff
Target 1 >= 1.5R AND Target 2 >= 2.0R (absolute distances, long or
short) — book partial profit at T1, trail the rest toward T2. Otherwise
WAIT, unless a separately validated strategy justifies an override,
passed explicitly and recorded on the signal.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field

@dataclass
class Signal:
    symbol: str
    direction: str            # Bullish / Bearish / Neutral
    setup: str                # Intraday / Swing
    classification: str       # STRONG BUY SETUP / BUY SETUP / SELL SETUP / HOLD / WAIT / AVOID
    entry_zone: str
    trigger: str
    stop_loss: float | None
    target1: float | None
    target2: float | None
    risk_reward: float | None   # Target 1 R multiple (back-compat)
    holding_period: str
    confidence: float         # 1–10
    setup_score: float        # 0–100 (ranking total)
    reason: str
    invalidation: str
    confirmed: bool = False   # False = early indication, pending market confirmation
    notes: list[str] = field(default_factory=list)
    target1_r: float | None = None
    target2_r: float | None = None

def make_signal(symbol: str, setup_score: float, entry: float, stop_loss: float,
                target1: float, target2: float, profile: dict,
                direction: str = "Bullish", setup: str = "Swing",
                trigger: str = "", reason: str = "", extended: bool = False,
                confirmed: bool = False, rr_override_justification: str = "",
                score_coverage_pct: float | None = None) -> Signal:
    # Geometry validation FIRST (Phase 1 safety): invalid levels are
    # rejected outright; the R:R override can never bypass this.
    # Long (Bullish): stop < entry < T1 <= T2.
    # Short (Bearish): T2 <= T1 < entry < stop.
    # Missing/NaN/inf/non-positive values are rejected, never repaired.
    vals = {"entry": entry, "stop_loss": stop_loss,
            "target1": target1, "target2": target2}
    for name, v in vals.items():
        if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) \
                or not math.isfinite(v) or v <= 0:
            raise ValueError(f"invalid {name}: {v!r} (must be a positive finite number)")
    if direction == "Bearish":
        if not (target2 <= target1 < entry < stop_loss):
            raise ValueError(
                f"invalid short geometry: require T2 <= T1 < entry < stop, "
                f"got T2={target2} T1={target1} entry={entry} stop={stop_loss}")
    elif direction == "Bullish":
        if not (stop_loss < entry < target1 <= target2):
            raise ValueError(
                f"invalid long geometry: require stop < entry < T1 <= T2, "
                f"got stop={stop_loss} entry={entry} T1={target1} T2={target2}")
    else:
        raise ValueError(f"invalid direction: {direction!r} (Bullish|Bearish)")
    risk = abs(entry - stop_loss)
    t1_r = round(abs(target1 - entry) / risk, 2) if risk else None
    t2_r = round(abs(target2 - entry) / risk, 2) if risk and target2 is not None else None
    rr = t1_r
    risk_cfg = profile.get("risk", {})
    t1_min = float(risk_cfg.get("target1_min_r", 1.5))
    t2_min = float(risk_cfg.get("target2_min_r", 2.0))
    rr_pass = t1_r is not None and t2_r is not None and t1_r >= t1_min and t2_r >= t2_min
    notes = []
    if extended:
        cls = "WAIT"
        notes.append("Extended move — do not chase; wait for pullback/retest.")
    elif not rr_pass and not rr_override_justification:
        cls = "WAIT"
        notes.append(f"R:R gate fail: T1 {t1_r}R (min {t1_min}R), T2 {t2_r}R "
                     f"(min {t2_min}R) — no trade is the decision.")
    elif not confirmed:
        cls = "WAIT" if setup_score < 65 else (
            "SELL SETUP" if direction == "Bearish" else "BUY SETUP")
        notes.append("Conditional: trigger must confirm after market open.")
    else:
        strong = "STRONG SELL SETUP" if direction == "Bearish" else "STRONG BUY SETUP"
        base = "SELL SETUP" if direction == "Bearish" else "BUY SETUP"
        cls = strong if setup_score >= 80 else base
    # Thin-data guard: a renormalised score on low coverage must not
    # become a BUY/SELL setup (Phase 1 safety, bug 3/4 interaction).
    if score_coverage_pct is not None and score_coverage_pct < 60 \
            and cls in ("BUY SETUP", "SELL SETUP", "STRONG BUY SETUP", "STRONG SELL SETUP"):
        cls = "WAIT"
        notes.append(f"Score coverage {score_coverage_pct:.0f}% < 60% — "
                     "insufficient verified data for a setup; WAIT.")
    if rr_override_justification:
        notes.append(f"R:R override justified: {rr_override_justification}")
    confidence = round(max(1.0, min(10.0, setup_score / 10 - (1.5 if extended else 0))), 1)
    return Signal(
        symbol=symbol, direction=direction, setup=setup, classification=cls,
        entry_zone=f"{entry:.2f}", trigger=trigger or f"price confirms {'below' if direction == 'Bearish' else 'above'} {entry:.2f} with volume",
        stop_loss=stop_loss, target1=target1, target2=target2, risk_reward=rr,
        holding_period="intraday (square-off same day)" if setup == "Intraday" else "2–15 trading sessions",
        confidence=confidence, setup_score=setup_score, reason=reason,
        invalidation=f"close {'below' if direction == 'Bullish' else 'above'} {stop_loss:.2f}",
        confirmed=confirmed, notes=notes, target1_r=t1_r, target2_r=t2_r)

def swing_levels(df, profile: dict) -> dict:
    """Code-calculated swing entry/stop/T1/T2 from daily bars.

    Approved rules (22 Dec 2026, config `swing:`): long-only; setup
    close>EMA20&EMA50, RSI 50-70, relvol>=1.2x20d; entry trigger
    prior-day high+0.1%, zone to +0.5%, no chase gap>2% (checked by
    caller vs live price); stop max(10-session swing low,
    entry-1.5*ATR14) but at least 0.5*ATR below entry; reject stop
    distance>8%; T1 entry+1.5R (partial 50%), T2 entry+2.5R or prior
    swing high if nearer but >=2.0R else reject/WAIT; invalidation
    close<EMA20 or stop; time stop 15 sessions; >=60 bars required.
    Returns {ok, reason, ...levels}; never invents missing data.
    """
    from . import indicators
    cfg = (profile or {}).get("swing", {})
    min_bars = int(cfg.get("min_bars", 60))
    if df is None or len(df) < min_bars:
        return {"ok": False, "reason": f"insufficient bars: {0 if df is None else len(df)} < {min_bars}"}
    df = df.tail(260).reset_index(drop=True)
    if df[["open", "high", "low", "close", "volume"]].isna().any().any():
        return {"ok": False, "reason": "missing/NaN bar data — unverified, WAIT"}
    snap = indicators.snapshot(df)
    close = snap["close"]
    if not (close > snap["ema20"] and close > snap["ema50"]):
        return {"ok": False, "reason": "setup fail: close not above EMA20 and EMA50"}
    rsi_lo, rsi_hi = float(cfg.get("rsi_min", 50)), float(cfg.get("rsi_max", 70))
    if not (rsi_lo <= snap["rsi14"] <= rsi_hi):
        return {"ok": False, "reason": f"setup fail: RSI {snap['rsi14']:.1f} outside {rsi_lo:.0f}-{rsi_hi:.0f}"}
    relvol_min = float(cfg.get("rel_volume_min", 1.2))
    if not (snap["rel_volume"] >= relvol_min):
        return {"ok": False, "reason": f"setup fail: relative volume {snap['rel_volume']:.2f} < {relvol_min}"}
    atr = snap["atr14"]
    if not (atr and math.isfinite(atr) and atr > 0):
        return {"ok": False, "reason": "ATR unavailable — unverified, WAIT"}
    entry = float(df["high"].iloc[-1]) * (1 + float(cfg.get("trigger_buffer_pct", 0.1)) / 100)
    swing_low = float(df.tail(int(cfg.get("swing_lookback", 10)))["low"].min())
    stop = max(swing_low, entry - float(cfg.get("atr_stop_mult", 1.5)) * atr)
    stop = min(stop, entry - float(cfg.get("min_stop_atr_mult", 0.5)) * atr)
    if stop >= entry:
        return {"ok": False, "reason": "invalid stop geometry"}
    risk = entry - stop
    if risk / entry * 100 > float(cfg.get("max_stop_distance_pct", 8.0)):
        return {"ok": False, "reason": f"stop distance {risk/entry*100:.1f}% > 8% — rejected"}
    t1 = entry + 1.5 * risk
    swing_high = float(df.tail(60)["high"].max())
    t2 = entry + float(cfg.get("target2_r", 2.5)) * risk
    if entry + 2.0 * risk <= swing_high < t2:
        t2 = swing_high
    if (t2 - entry) / risk < 2.0:
        return {"ok": False, "reason": "T2 below 2.0R — WAIT"}
    return {"ok": True, "reason": "swing setup rules met",
            "entry": round(entry, 2),
            "entry_zone_high": round(entry * (1 + float(cfg.get("entry_zone_pct", 0.5)) / 100), 2),
            "no_chase_above": round(entry * (1 + float(cfg.get("no_chase_gap_pct", 2.0)) / 100), 2),
            "stop": round(stop, 2), "target1": round(t1, 2), "target2": round(t2, 2),
            "partial_exit_pct_at_t1": 50,
            "invalidation": f"close below EMA20 ({snap['ema20']:.2f}) or stop {stop:.2f}",
            "time_stop_sessions": int(cfg.get("time_stop_sessions", 15)),
            "rsi14": round(snap["rsi14"], 1), "rel_volume": round(snap["rel_volume"], 2),
            "atr14": round(atr, 2), "bars": len(df)}
