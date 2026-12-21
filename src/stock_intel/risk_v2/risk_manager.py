"""Portfolio risk manager (Phase 3.1): pre-trade research checks.

Profiles:
- ``v1`` (DEFAULT, live): 0.75% risk/trade, max 5 simultaneous positions,
  25% max single position — exactly the V1 defaults in config/profile.yaml.
  Limits V1 never specified (daily loss, total exposure, sector cap) are
  None here and reported as NOT_CONFIGURED, not silently invented.
- ``v2_pending_approval``: 0.5% risk/trade, max 4 positions, 1.5% daily
  loss limit, plus proposed exposure/sector caps. Selecting it is an
  explicit caller choice for research comparison; it changes no live
  default and takes effect only if the user approves it.

Checks: per-trade risk, daily loss, concurrency, sector concentration,
correlation (only from supplied return series; otherwise UNAVAILABLE),
liquidity participation, price band/circuit, total exposure, overnight
gap scenario, duplicate-setup protection. A decision is information for
a manual decision; it is not an order and carries no order payload.
"""
from __future__ import annotations

import dataclasses
import math


@dataclasses.dataclass(frozen=True)
class RiskProfile:
    name: str
    risk_per_trade_pct: float
    max_positions: int
    max_single_position_pct: float = 25.0
    daily_loss_limit_pct: float | None = None
    max_total_exposure_pct: float | None = None
    max_sector_pct: float | None = None
    max_correlation: float = 0.8
    max_participation_pct_of_adv: float = 5.0   # position vs avg daily vol value
    overnight_gap_shock_pct: float = 5.0        # scenario, not a forecast
    status: str = "live_default"


PROFILES = {
    "v1": RiskProfile(name="v1", risk_per_trade_pct=0.75, max_positions=5,
                      status="live_default"),
    "v2_pending_approval": RiskProfile(
        name="v2_pending_approval", risk_per_trade_pct=0.5, max_positions=4,
        daily_loss_limit_pct=1.5, max_total_exposure_pct=80.0,
        max_sector_pct=40.0, status="PENDING_APPROVAL_not_live"),
}
DEFAULT_PROFILE = "v1"


@dataclasses.dataclass
class OpenPosition:
    symbol: str
    sector: str = ""
    value_inr: float = 0.0
    risk_inr: float = 0.0          # entry-to-stop risk still at stake
    style: str = "swing"           # intraday | swing
    setup_id: str = ""


@dataclasses.dataclass
class ProposedTrade:
    symbol: str
    sector: str = ""
    value_inr: float = 0.0
    risk_inr: float = 0.0          # incl. costs/slippage estimate
    style: str = "swing"
    setup_id: str = ""
    avg_daily_turnover_inr: float | None = None
    price_band_pct: float | None = None     # e.g. 5 / 10 / 20; None unknown
    circuit_locked: bool = False


@dataclasses.dataclass
class RiskDecision:
    allowed: bool
    profile: str
    profile_status: str
    checks: list[dict]             # name, status PASS|FAIL|WARN|UNAVAILABLE|NOT_CONFIGURED, detail

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def _pearson(a: list[float], b: list[float]) -> float | None:
    n = min(len(a), len(b))
    if n < 10:
        return None
    a, b = a[-n:], b[-n:]
    ma, mb = sum(a) / n, sum(b) / n
    num = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    den = math.sqrt(sum((x - ma) ** 2 for x in a)
                    * sum((y - mb) ** 2 for y in b))
    return num / den if den else None


def evaluate_trade(proposed: ProposedTrade, open_positions: list[OpenPosition],
                   *, capital_inr: float,
                   realised_pnl_today_inr: float = 0.0,
                   profile: str | RiskProfile = DEFAULT_PROFILE,
                   return_series: dict[str, list[float]] | None = None
                   ) -> RiskDecision:
    """Run all checks; allowed only if no check FAILs. WARN/UNAVAILABLE
    are surfaced, never hidden, but do not by themselves block."""
    prof = PROFILES[profile] if isinstance(profile, str) else profile
    if capital_inr <= 0:
        raise ValueError("capital_inr must be positive")
    checks: list[dict] = []

    def add(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    risk_pct = proposed.risk_inr / capital_inr * 100
    add("per_trade_risk",
        "PASS" if risk_pct <= prof.risk_per_trade_pct else "FAIL",
        f"risk Rs{proposed.risk_inr:,.0f} = {risk_pct:.2f}% of capital "
        f"(limit {prof.risk_per_trade_pct}% [{prof.name}])")

    if prof.daily_loss_limit_pct is None:
        add("daily_loss", "NOT_CONFIGURED",
            f"profile {prof.name} sets no daily loss limit; realised today "
            f"Rs{realised_pnl_today_inr:,.0f} reported only")
    else:
        loss_pct = max(0.0, -realised_pnl_today_inr) / capital_inr * 100
        add("daily_loss",
            "PASS" if loss_pct < prof.daily_loss_limit_pct else "FAIL",
            f"realised loss today {loss_pct:.2f}% of capital "
            f"(limit {prof.daily_loss_limit_pct}%)")

    add("concurrency",
        "PASS" if len(open_positions) < prof.max_positions else "FAIL",
        f"{len(open_positions)} open, limit {prof.max_positions} "
        f"[{prof.name}]")

    single_pct = proposed.value_inr / capital_inr * 100
    add("single_position_exposure",
        "PASS" if single_pct <= prof.max_single_position_pct else "FAIL",
        f"position {single_pct:.1f}% of capital "
        f"(limit {prof.max_single_position_pct}%)")

    total_pct = (sum(p.value_inr for p in open_positions)
                 + proposed.value_inr) / capital_inr * 100
    if prof.max_total_exposure_pct is None:
        add("total_exposure", "NOT_CONFIGURED",
            f"total exposure would be {total_pct:.1f}%; profile "
            f"{prof.name} sets no cap")
    else:
        add("total_exposure",
            "PASS" if total_pct <= prof.max_total_exposure_pct else "FAIL",
            f"total exposure {total_pct:.1f}% "
            f"(limit {prof.max_total_exposure_pct}%)")

    if not proposed.sector:
        add("sector_concentration", "UNAVAILABLE",
            "sector not supplied; concentration not assessed")
    elif prof.max_sector_pct is None:
        sector_pct = (sum(p.value_inr for p in open_positions
                          if p.sector == proposed.sector)
                      + proposed.value_inr) / capital_inr * 100
        add("sector_concentration", "NOT_CONFIGURED",
            f"{proposed.sector} would be {sector_pct:.1f}% of capital; "
            f"profile {prof.name} sets no sector cap")
    else:
        sector_pct = (sum(p.value_inr for p in open_positions
                          if p.sector == proposed.sector)
                      + proposed.value_inr) / capital_inr * 100
        add("sector_concentration",
            "PASS" if sector_pct <= prof.max_sector_pct else "FAIL",
            f"{proposed.sector} would be {sector_pct:.1f}% of capital "
            f"(limit {prof.max_sector_pct}%)")

    series = return_series or {}
    if proposed.symbol not in series or not open_positions:
        add("correlation", "UNAVAILABLE",
            "return series not supplied for proposed/open symbols; "
            "correlation not assessed (not assumed low)")
    else:
        worst, worst_sym = None, ""
        for p in open_positions:
            if p.symbol in series:
                c = _pearson(series[proposed.symbol], series[p.symbol])
                if c is not None and (worst is None or c > worst):
                    worst, worst_sym = c, p.symbol
        if worst is None:
            add("correlation", "UNAVAILABLE",
                "insufficient overlapping return history (<10 obs)")
        else:
            add("correlation",
                "FAIL" if worst > prof.max_correlation else "PASS",
                f"max correlation {worst:.2f} vs {worst_sym} "
                f"(limit {prof.max_correlation})")

    if not proposed.avg_daily_turnover_inr:
        add("liquidity", "UNAVAILABLE",
            "avg daily turnover not supplied; exit liquidity not assessed")
    else:
        part = proposed.value_inr / proposed.avg_daily_turnover_inr * 100
        add("liquidity",
            "PASS" if part <= prof.max_participation_pct_of_adv else "FAIL",
            f"position is {part:.2f}% of avg daily turnover "
            f"(limit {prof.max_participation_pct_of_adv}%)")

    if proposed.circuit_locked:
        add("price_band_circuit", "FAIL",
            "circuit-locked: entry/exit may be impossible; do not rely on "
            "a stop in a locked circuit")
    elif proposed.price_band_pct is None:
        add("price_band_circuit", "UNAVAILABLE",
            "price band not supplied; circuit risk not assessed")
    elif proposed.price_band_pct <= 5:
        add("price_band_circuit", "WARN",
            f"{proposed.price_band_pct:.0f}% price band: gap/circuit risk "
            "is material; stop may not execute near its level")
    else:
        add("price_band_circuit", "PASS",
            f"{proposed.price_band_pct:.0f}% price band")

    if proposed.style == "swing":
        gap_loss = proposed.value_inr * prof.overnight_gap_shock_pct / 100
        gap_pct = gap_loss / capital_inr * 100
        add("overnight_gap",
            "WARN" if gap_pct > prof.risk_per_trade_pct else "PASS",
            f"scenario: {prof.overnight_gap_shock_pct:.0f}% overnight gap "
            f"= Rs{gap_loss:,.0f} ({gap_pct:.2f}% of capital), beyond the "
            "stop-based risk; scenario only, not a forecast")
    else:
        add("overnight_gap", "PASS",
            "intraday style: flat same day, no overnight gap if discipline "
            "holds")

    dup = [p for p in open_positions
           if p.symbol == proposed.symbol
           and (not proposed.setup_id or not p.setup_id
                or p.setup_id == proposed.setup_id)]
    add("duplicate_setup", "FAIL" if dup else "PASS",
        f"already open in {proposed.symbol} with same/unspecified setup: "
        "duplicate-setup protection" if dup else
        "no duplicate open setup in this symbol")

    return RiskDecision(
        allowed=all(c["status"] != "FAIL" for c in checks),
        profile=prof.name, profile_status=prof.status, checks=checks)
