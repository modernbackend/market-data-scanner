"""Position sizing. Quantity = floor(max rupee risk / risk per share),
then capped by single-position exposure. Costs/slippage are charged
against the risk budget, not ignored.
"""
from __future__ import annotations
import math

def position_size(capital: float, entry: float, stop_loss: float,
                  risk_pct: float = 0.75, max_position_pct: float = 25.0,
                  cost_pct_round_trip: float = 0.12,
                  slippage_pct_per_side: float = 0.03) -> dict:
    if entry <= 0 or stop_loss <= 0 or entry == stop_loss:
        raise ValueError("entry/stop must be positive and different")
    risk_per_share = abs(entry - stop_loss)
    friction_per_share = entry * (cost_pct_round_trip + 2 * slippage_pct_per_side) / 100
    max_risk = capital * risk_pct / 100
    qty_risk = math.floor(max_risk / (risk_per_share + friction_per_share))
    qty_cap = math.floor(capital * max_position_pct / 100 / entry)
    qty = max(0, min(qty_risk, qty_cap))
    return {
        "capital": capital, "risk_pct": risk_pct, "max_risk_inr": round(max_risk, 2),
        "entry": entry, "stop_loss": stop_loss,
        "risk_per_share": round(risk_per_share, 2),
        "friction_per_share": round(friction_per_share, 2),
        "quantity": qty, "position_value": round(qty * entry, 2),
        "position_pct_of_capital": round(qty * entry / capital * 100, 1) if capital else 0,
        "capped_by": "exposure cap" if qty_cap < qty_risk else "risk budget",
    }

def sizing_table(entry: float, stop_loss: float, profile: dict) -> list[dict]:
    r = profile["risk"]
    return [position_size(cap, entry, stop_loss, r["risk_per_trade_pct"],
                          r["max_single_position_pct"], r["round_trip_cost_pct"],
                          r["slippage_pct_per_side"])
            for cap in (profile["capital_inr"]["min"],
                        profile["capital_inr"]["default"],
                        profile["capital_inr"]["max"])]
