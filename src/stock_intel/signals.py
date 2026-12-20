"""Conditional signal generation. WAIT/AVOID are first-class outcomes;
a signal is never forced. Default gate: R:R to Target 1 >= profile minimum
(1:2) unless a separately validated strategy justifies otherwise — that
justification must be passed explicitly and is recorded on the signal.
"""
from __future__ import annotations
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
    risk_reward: float | None
    holding_period: str
    confidence: float         # 1–10
    setup_score: float        # 0–100 (ranking total)
    reason: str
    invalidation: str
    confirmed: bool = False   # False = early indication, pending market confirmation
    notes: list[str] = field(default_factory=list)

def make_signal(symbol: str, setup_score: float, entry: float, stop_loss: float,
                target1: float, target2: float, profile: dict,
                direction: str = "Bullish", setup: str = "Swing",
                trigger: str = "", reason: str = "", extended: bool = False,
                confirmed: bool = False, rr_override_justification: str = "") -> Signal:
    risk = abs(entry - stop_loss)
    reward = abs(target1 - entry)
    rr = round(reward / risk, 2) if risk else None
    min_rr = profile["risk"]["min_risk_reward"]
    notes = []
    if extended:
        cls = "WAIT"
        notes.append("Extended move — do not chase; wait for pullback/retest.")
    elif rr is None or (rr < min_rr and not rr_override_justification):
        cls = "WAIT"
        notes.append(f"R:R {rr} below minimum 1:{min_rr} — no trade is the decision.")
    elif not confirmed:
        cls = "WAIT" if setup_score < 65 else "BUY SETUP"
        notes.append("Conditional: trigger must confirm after market open.")
    else:
        cls = "STRONG BUY SETUP" if setup_score >= 80 else "BUY SETUP"
    if rr_override_justification:
        notes.append(f"R:R override justified: {rr_override_justification}")
    confidence = round(max(1.0, min(10.0, setup_score / 10 - (1.5 if extended else 0))), 1)
    return Signal(
        symbol=symbol, direction=direction, setup=setup, classification=cls,
        entry_zone=f"{entry:.2f}", trigger=trigger or f"price confirms above {entry:.2f} with volume",
        stop_loss=stop_loss, target1=target1, target2=target2, risk_reward=rr,
        holding_period="intraday (square-off same day)" if setup == "Intraday" else "2–15 trading sessions",
        confidence=confidence, setup_score=setup_score, reason=reason,
        invalidation=f"close {'below' if direction == 'Bullish' else 'above'} {stop_loss:.2f}",
        confirmed=confirmed, notes=notes)
