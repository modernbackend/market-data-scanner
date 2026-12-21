"""Exit planner (Phase 3.1): stops, targets, R:R, flat-by, gap disclosure.

Stop candidates: structural level, ATR multiple, opening-range low (long).
The selected stop is the tightest valid candidate on the correct side of
entry; every candidate is reported so the choice is auditable. Targets:
supplied levels, or R-multiples when none are supplied. R:R is reported
against BOTH 1.5R and 2R; this module does not change the V1 gate
(signals.py / config min_risk_reward 2.0, 1.5R-vs-2R conflict still open).
Levels are tick-rounded conservatively (stops away from entry, targets
toward entry) so rounding never flatters R:R. Long setups are the primary
case; short is supported symmetrically for research completeness.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

from ..india import DEFAULT_TICK_INR, tick_round

DEFAULT_FLAT_BY_IST = _dt.time(15, 15)


@dataclasses.dataclass
class ExitPlan:
    entry: float
    direction: str               # long | short
    style: str                   # intraday | swing
    stop_loss: float
    stop_basis: str
    stop_candidates: dict        # basis -> tick-rounded level
    risk_per_share: float
    targets: list[dict]          # level, rr, meets_1_5r, meets_2r, basis
    flat_by_ist: str | None      # intraday only
    disclosures: list[str]

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def plan_exit(entry: float, *, style: str = "swing", direction: str = "long",
              structural_stop: float | None = None,
              atr: float | None = None, atr_mult: float = 1.5,
              opening_range_low: float | None = None,
              opening_range_high: float | None = None,
              target_levels: list[float] | None = None,
              tick_inr: float = DEFAULT_TICK_INR,
              flat_by_ist: _dt.time = DEFAULT_FLAT_BY_IST) -> ExitPlan:
    if entry <= 0:
        raise ValueError("entry must be positive")
    if style not in ("intraday", "swing"):
        raise ValueError("style must be intraday or swing")
    if direction not in ("long", "short"):
        raise ValueError("direction must be long or short")
    long = direction == "long"
    raw: dict[str, float] = {}
    if structural_stop:
        raw["structural"] = structural_stop
    if atr:
        raw[f"atr_x{atr_mult}"] = entry - atr_mult * atr if long \
            else entry + atr_mult * atr
    or_level = opening_range_low if long else opening_range_high
    if or_level:
        raw["opening_range"] = or_level
    if not raw:
        raise ValueError("supply at least one stop basis: structural_stop, "
                         "atr, or opening range")
    # Tick-round stops away from entry (conservative), keep valid side only.
    candidates = {}
    for basis, lvl in raw.items():
        rounded = tick_round(lvl, tick_inr, "down" if long else "up")
        if (long and rounded < entry) or (not long and rounded > entry):
            candidates[basis] = rounded
    if not candidates:
        raise ValueError(f"no stop candidate on the valid side of entry "
                         f"{entry}: {raw}")
    stop_basis = (max if long else min)(candidates, key=candidates.get)
    stop = candidates[stop_basis]
    risk = abs(entry - stop)

    targets: list[dict] = []
    if target_levels:
        levels = [(tick_round(t, tick_inr, "down" if long else "up"),
                   "supplied_level") for t in target_levels]
        levels = [(t, b) for t, b in levels
                  if (t > entry if long else t < entry)]
        if not levels:
            raise ValueError("no supplied target on the valid side of entry")
    else:
        levels = [(tick_round(entry + (r * risk if long else -r * risk),
                               tick_inr, "down" if long else "up"),
                   f"{r}R_multiple") for r in (1.5, 2.0, 3.0)]
    for lvl, basis in sorted(levels, key=lambda x: abs(x[0] - entry)):
        rr = abs(lvl - entry) / risk if risk else 0
        targets.append({"level": lvl, "basis": basis, "rr": round(rr, 2),
                        "meets_1_5r": rr >= 1.5, "meets_2r": rr >= 2.0})

    disclosures = [
        "R:R reported vs both 1.5R and 2R; the V1 gate is unchanged by "
        "this planner (1.5R Target-1 vs 2R gate conflict still open).",
        "Gap risk: price can open/trade through the stop (circuit, news, "
        "illiquidity); realised loss can exceed risk_per_share. Stops do "
        "not guarantee an exit price.",
    ]
    flat_by = None
    if style == "intraday":
        flat_by = flat_by_ist.strftime("%H:%M")
        disclosures.append(
            f"Intraday: flat by {flat_by} IST regardless of target "
            "(configurable); do not convert to overnight by default.")
    else:
        disclosures.append(
            "Swing: overnight/weekend gap risk applies every night held; "
            "size for a gap through the stop, not just to it.")
    if len(candidates) > 1:
        disclosures.append(
            f"Selected tightest valid stop ({stop_basis} {stop}); "
            f"alternatives reported in stop_candidates.")
    return ExitPlan(entry=entry, direction=direction, style=style,
                    stop_loss=stop, stop_basis=stop_basis,
                    stop_candidates=candidates,
                    risk_per_share=round(risk, 4), targets=targets,
                    flat_by_ist=flat_by, disclosures=disclosures)
