"""INR position sizer (Phase 3.1): research proposal, never an order.

Quantity is the minimum of independent caps: risk budget (incl. Indian
costs + slippage per share), single-position exposure, cash available
after reserve, lot-size rounding, liquidity participation, and a
price-band haircut. Every cap is reported so the binding constraint is
visible. The V1 sizer (risk.position_size) is called as a baseline
cross-check rather than re-derived silently. Output deliberately has no
order-payload fields (no order type/validity/product/exchange routing):
it is a quantity proposal for a manual decision.
"""
from __future__ import annotations

import dataclasses
import math

from ..india import IndianCostModel, tick_round
from ..risk import position_size as _v1_position_size
from .risk_manager import PROFILES


@dataclasses.dataclass
class SizingProposal:
    capital_inr: float
    entry: float
    stop_loss: float
    quantity: int
    position_value_inr: float
    risk_inr_incl_costs: float
    risk_pct_of_capital: float
    caps: dict                    # cap name -> max quantity under that cap
    capped_by: str
    costs_estimate: dict
    cash_required_inr: float
    profile: str
    notes: list[str]

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def size_position(entry: float, stop_loss: float, *,
                  capital_inr: float = 200_000,
                  profile: str = "v1",
                  risk_pct: float | None = None,
                  max_position_pct: float | None = None,
                  cash_reserve_pct: float = 10.0,
                  available_cash_inr: float | None = None,
                  lot_size: int = 1,
                  avg_daily_volume: float | None = None,
                  max_participation_pct: float = 5.0,
                  price_band_pct: float | None = None,
                  cost_model: IndianCostModel | None = None,
                  tick_inr: float = 0.05) -> SizingProposal:
    prof = PROFILES[profile]
    risk_pct = prof.risk_per_trade_pct if risk_pct is None else risk_pct
    max_position_pct = prof.max_single_position_pct \
        if max_position_pct is None else max_position_pct
    entry = tick_round(entry, tick_inr, "up")       # pay up, conservative
    stop_loss = tick_round(stop_loss, tick_inr, "down")
    if entry <= 0 or stop_loss <= 0 or stop_loss >= entry:
        raise ValueError("long sizing needs 0 < stop_loss < entry")
    if capital_inr <= 0 or lot_size < 1:
        raise ValueError("capital_inr > 0 and lot_size >= 1 required")
    cm = cost_model or IndianCostModel()
    risk_per_share = entry - stop_loss
    # Friction depends on quantity (flat brokerage); iterate once from the
    # risk-only quantity so the estimate uses a realistic quantity.
    budget = capital_inr * risk_pct / 100
    qty0 = max(1, int(budget // risk_per_share))
    friction = cm.round_trip_cost_per_share(entry, qty0, stop_loss)
    caps: dict[str, int] = {}
    caps["risk_budget"] = int(budget // (risk_per_share + friction))
    caps["exposure_cap"] = int(capital_inr * max_position_pct / 100 // entry)
    cash = available_cash_inr if available_cash_inr is not None \
        else capital_inr * (1 - cash_reserve_pct / 100)
    caps["cash_after_reserve"] = int(cash // entry)
    if avg_daily_volume:
        caps["liquidity_participation"] = int(
            avg_daily_volume * max_participation_pct / 100)
    notes = [f"profile {profile} ({prof.status}); risk {risk_pct}% of "
             f"Rs{capital_inr:,.0f} = Rs{budget:,.0f} budget",
             "research quantity proposal only; manual decision, no order "
             "payload is produced"]
    if price_band_pct is not None and price_band_pct <= 5:
        # Narrow band: a circuit move can trap the exit; halve the risk cap.
        caps["price_band_haircut"] = caps["risk_budget"] // 2
        notes.append(f"{price_band_pct:.0f}% price band: risk cap halved "
                     "for circuit/gap risk")
    qty = max(0, min(caps.values()))
    capped_by = min(caps, key=caps.get)
    if lot_size > 1:
        qty = (qty // lot_size) * lot_size
        notes.append(f"rounded down to lot size {lot_size}")
    costs = cm.breakdown(qty, entry, stop_loss) if qty else \
        cm.breakdown(0, entry, stop_loss)
    risk_inr = qty * risk_per_share + costs["total_inr"]
    v1 = _v1_position_size(capital_inr, entry, stop_loss, risk_pct,
                           max_position_pct)
    notes.append(f"V1 baseline sizer quantity {v1['quantity']} "
                 f"(flat-cost model) for cross-check")
    if qty == 0:
        notes.append("quantity 0: a cap binds at zero; no trade is the "
                     "proposal")
    return SizingProposal(
        capital_inr=capital_inr, entry=entry, stop_loss=stop_loss,
        quantity=qty, position_value_inr=round(qty * entry, 2),
        risk_inr_incl_costs=round(risk_inr, 2),
        risk_pct_of_capital=round(risk_inr / capital_inr * 100, 3),
        caps=caps, capped_by=capped_by, costs_estimate=costs,
        cash_required_inr=round(qty * entry, 2), profile=profile,
        notes=notes)


def sizing_scenarios(entry: float, stop_loss: float,
                     capitals=(100_000, 200_000, 300_000),
                     **kwargs) -> list[SizingProposal]:
    """Rs 1 / 2 / 3 lakh scenarios (the user's stated capital range)."""
    return [size_position(entry, stop_loss, capital_inr=c, **kwargs)
            for c in capitals]
