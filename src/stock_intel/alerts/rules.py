"""Informational alert rules (Phase 3.1): evaluation function only.

No scheduler is created and nothing is sent anywhere; a caller (existing
Muse schedule, manual run) evaluates rules against supplied quotes and
decides what to do with the events. Dedup + cooldown suppress repeats.
IST calendar awareness: price-based alerts do not fire on weekends/
holidays or outside the session; staleness/expiry/session-end alerts
still can, because those are exactly the ones that matter then. Alerts
are information, never trade instructions.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

from ..india import DEFAULT_CALENDAR, MarketCalendar, ensure_ist

PRICE_KINDS = {"price_above", "price_below", "breakout", "stop_hit",
               "target_hit"}
ALL_KINDS = PRICE_KINDS | {"setup_expiry", "session_end", "data_staleness",
                           "news"}


@dataclasses.dataclass(frozen=True)
class AlertRule:
    rule_id: str
    symbol: str
    kind: str
    level: float | None = None
    cooldown_minutes: float = 30.0
    expires_at: _dt.datetime | None = None
    stale_after_minutes: float = 15.0

    def __post_init__(self):
        if self.kind not in ALL_KINDS:
            raise ValueError(f"unknown alert kind {self.kind!r}")


@dataclasses.dataclass
class AlertEvent:
    rule_id: str
    symbol: str
    kind: str
    message: str
    fired_at_ist: str
    informational_only: bool = True

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def evaluate_alerts(rules: list[AlertRule], quotes: dict, *,
                    now: _dt.datetime,
                    last_fired: dict[str, _dt.datetime] | None = None,
                    calendar: MarketCalendar = DEFAULT_CALENDAR,
                    news_symbols: set[str] | None = None) -> dict:
    """quotes: {symbol: {"price": float, "observed_at": datetime}}.
    Returns {"events": [...], "suppressed": [{rule_id, reason}]}.
    Caller persists last_fired from returned events for cooldown."""
    now_ist = ensure_ist(now)
    last_fired = last_fired or {}
    events: list[AlertEvent] = []
    suppressed: list[dict] = []
    trading = calendar.is_trading_day(now_ist.date())
    in_session = calendar.is_market_open(now_ist)

    def fire(rule, message):
        prev = last_fired.get(rule.rule_id)
        if prev is not None and (now_ist - ensure_ist(prev)).total_seconds() \
                < rule.cooldown_minutes * 60:
            suppressed.append({"rule_id": rule.rule_id,
                               "reason": f"cooldown {rule.cooldown_minutes:.0f}m"})
            return
        if any(e.rule_id == rule.rule_id for e in events):
            suppressed.append({"rule_id": rule.rule_id,
                               "reason": "duplicate in this evaluation"})
            return
        events.append(AlertEvent(rule.rule_id, rule.symbol, rule.kind,
                                 message, now_ist.isoformat()))

    for rule in rules:
        q = quotes.get(rule.symbol) or {}
        price, observed = q.get("price"), q.get("observed_at")
        if rule.kind in PRICE_KINDS:
            if not trading:
                suppressed.append({"rule_id": rule.rule_id, "reason":
                                   "non-trading day (weekend/holiday IST)"})
                continue
            if not in_session:
                suppressed.append({"rule_id": rule.rule_id,
                                   "reason": "outside IST session"})
                continue
            if price is None or rule.level is None:
                suppressed.append({"rule_id": rule.rule_id,
                                   "reason": "price/level unavailable"})
                continue
            hit = {"price_above": price >= rule.level,
                   "breakout": price >= rule.level,
                   "target_hit": price >= rule.level,
                   "price_below": price <= rule.level,
                   "stop_hit": price <= rule.level}[rule.kind]
            if hit:
                fire(rule, f"{rule.symbol} {rule.kind}: price {price:.2f} "
                           f"vs level {rule.level:.2f} (information only)")
        elif rule.kind == "setup_expiry":
            if rule.expires_at and now_ist >= ensure_ist(rule.expires_at):
                fire(rule, f"{rule.symbol} setup expired at "
                           f"{ensure_ist(rule.expires_at).isoformat()}")
        elif rule.kind == "session_end":
            bounds = calendar.session_bounds(now_ist.date())
            if bounds and now_ist >= bounds[1] - _dt.timedelta(minutes=15):
                fire(rule, f"IST session ends {bounds[1].time()}: "
                           "intraday flat-by check")
            elif not trading:
                suppressed.append({"rule_id": rule.rule_id,
                                   "reason": "non-trading day"})
        elif rule.kind == "data_staleness":
            if observed is None:
                fire(rule, f"{rule.symbol} quote timestamp unavailable: "
                           "treat data as stale")
            else:
                age = (now_ist - ensure_ist(observed)).total_seconds() / 60
                if age > rule.stale_after_minutes:
                    fire(rule, f"{rule.symbol} data {age:.0f} min old "
                               f"(limit {rule.stale_after_minutes:.0f})")
        elif rule.kind == "news":
            if news_symbols and rule.symbol in news_symbols:
                fire(rule, f"{rule.symbol} new filing/catalyst available "
                           "(information only; sentiment is not a signal)")
    return {"events": [e.to_dict() for e in events],
            "suppressed": suppressed,
            "evaluated_at_ist": now_ist.isoformat(),
            "trading_day": trading}
