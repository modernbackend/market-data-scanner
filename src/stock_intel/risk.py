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

def apply_portfolio_limits(candidates: list[dict], existing_positions: list[dict],
                           capital: float, profile: dict) -> list[dict]:
    """Enforce portfolio-level caps across existing + new positions
    (Phase 1 safety). Candidates are considered in given (rank) order;
    each is quantity-capped by remaining slots, remaining capital and
    remaining open-risk budget, or zeroed with an explicit note.
    Existing positions: [{symbol, quantity, entry, stop_loss}] supplied
    by the caller (open-positions file); none are invented here.
    Limits: risk.max_simultaneous_positions (default 5),
    total position value <= capital,
    total open risk <= risk.max_total_open_risk_pct of capital
    (default 3.75% = 5 x 0.75% per-trade risk; owner-configurable)."""
    r = profile.get("risk", {})
    max_pos = int(r.get("max_simultaneous_positions", 5))
    max_risk_inr = capital * float(r.get("max_total_open_risk_pct", 3.75)) / 100
    used_slots = len(existing_positions or [])
    used_value = sum(float(p["quantity"]) * float(p["entry"])
                     for p in (existing_positions or []))
    used_risk = sum(float(p["quantity"]) *
                    abs(float(p["entry"]) - float(p["stop_loss"]))
                    for p in (existing_positions or []))
    out = []
    for c in candidates:
        entry, stop = float(c["entry"]), float(c["stop_loss"])
        qty = int(c.get("quantity", 0))
        note = ""
        if qty > 0 and used_slots >= max_pos:
            qty, note = 0, f"portfolio limit: max {max_pos} open positions reached (incl. existing)"
        if qty > 0:
            by_value = math.floor(max(0.0, capital - used_value) / entry)
            if by_value < qty:
                qty = by_value
                note = "quantity capped by remaining capital (total value <= capital)"
        if qty > 0:
            per_share_risk = abs(entry - stop)
            by_risk = math.floor(max(0.0, max_risk_inr - used_risk) / per_share_risk) \
                if per_share_risk else 0
            if by_risk < qty:
                qty = by_risk
                note = "quantity capped by remaining total open-risk budget"
        if qty <= 0:
            qty = 0
            note = note or "portfolio limit: no remaining capital/risk budget"
        else:
            used_slots += 1
            used_value += qty * entry
            used_risk += qty * abs(entry - stop)
        out.append({**c, "quantity": qty, "portfolio_note": note})
    return out
