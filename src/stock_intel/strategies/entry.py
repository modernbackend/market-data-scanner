"""Entry confirmation (Phase 3.1): completed-candle breakouts only.

A wick above resistance is not a breakout. Confirmation requires a
*completed* 1/5/15-minute candle closing above the level (plus optional
tick buffer) with volume confirmation, inside allowed IST windows, on
fresh data, before the setup expires. Statuses: CONFIRMED / WAIT /
REJECT / EXPIRED / STALE. CONFIRMED means "the trigger condition was
met" for research/manual decision-making; it is not an order and this
module emits no order payload of any kind.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

from ..india import (DEFAULT_CALENDAR, DEFAULT_TICK_INR, MarketCalendar,
                     completed_bars, ensure_ist, tick_round)

ALLOWED_TIMEFRAMES_MIN = (1, 5, 15)


@dataclasses.dataclass(frozen=True)
class EntryConfig:
    timeframe_min: int = 5
    volume_confirm_mult: float = 1.5
    volume_required: bool = True   # False: volume reported, not gating
    buffer_ticks: int = 1                 # close must clear level + n ticks
    tick_inr: float = DEFAULT_TICK_INR
    # IST windows where no new intraday entry is confirmed (configurable).
    no_entry_windows: tuple = ((_dt.time(15, 0), _dt.time(15, 30)),)
    max_staleness_min: float | None = None  # default: 2x timeframe


@dataclasses.dataclass
class EntryAssessment:
    symbol: str
    status: str               # CONFIRMED | WAIT | REJECT | EXPIRED | STALE
    level: float
    reasons: list[str]
    last_completed_close: float | None = None
    rel_volume: float | None = None
    evaluated_at_ist: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def opening_range(bars, minutes: int = 15) -> dict | None:
    """Opening-range high/low from completed intraday bars of the latest
    session present. None when there is nothing to measure."""
    done = [b for b in completed_bars(bars)
            if isinstance(b.ts, _dt.datetime)]
    if not done:
        return None
    day = done[-1].day
    today = [b for b in done if b.day == day]
    start = ensure_ist(today[0].ts)
    window = [b for b in today
              if ensure_ist(b.ts) < start + _dt.timedelta(minutes=minutes)]
    if not window:
        return None
    return {"high": max(b.high for b in window),
            "low": min(b.low for b in window),
            "minutes": minutes, "bars": len(window), "day": str(day)}


def evaluate_entry(symbol: str, bars, level: float, *,
                   now: _dt.datetime,
                   setup_expires_at: _dt.datetime | None = None,
                   volume_baseline: float | None = None,
                   config: EntryConfig | None = None,
                   calendar: MarketCalendar = DEFAULT_CALENDAR
                   ) -> EntryAssessment:
    """Evaluate a long breakout trigger at `level` (ORB high or any level).

    volume_baseline: average volume per candle of this timeframe (e.g.
    opening-range or prior-session average). If omitted it is derived from
    the supplied completed bars excluding the last; if that is impossible,
    volume is reported unknown and the result is WAIT, never assumed.
    """
    cfg = config or EntryConfig()
    if cfg.timeframe_min not in ALLOWED_TIMEFRAMES_MIN:
        raise ValueError(f"timeframe must be one of {ALLOWED_TIMEFRAMES_MIN} min")
    now_ist = ensure_ist(now)
    done = [b for b in completed_bars(bars)
            if isinstance(b.ts, _dt.datetime)]
    out = EntryAssessment(symbol, "WAIT", level, [],
                          evaluated_at_ist=now_ist.isoformat())

    if setup_expires_at is not None and now_ist > ensure_ist(setup_expires_at):
        out.status = "EXPIRED"
        out.reasons.append(f"setup expired at "
                           f"{ensure_ist(setup_expires_at).isoformat()}")
        return out
    if not calendar.is_trading_day(now_ist.date()):
        out.status = "REJECT"
        out.reasons.append(f"{now_ist.date()} is not an NSE/BSE trading day "
                           "(weekend/holiday): no entry confirmation")
        return out
    if not done:
        out.status = "STALE"
        out.reasons.append("no completed intraday candles supplied")
        return out

    last = done[-1]
    out.last_completed_close = last.close
    bar_end = ensure_ist(last.ts) + _dt.timedelta(minutes=cfg.timeframe_min)
    max_age = cfg.max_staleness_min if cfg.max_staleness_min is not None \
        else 2 * cfg.timeframe_min
    age_min = (now_ist - bar_end).total_seconds() / 60
    if age_min > max_age:
        out.status = "STALE"
        out.reasons.append(
            f"last completed {cfg.timeframe_min}m candle ended "
            f"{bar_end.time()} IST, {age_min:.0f} min ago "
            f"(limit {max_age:.0f}): stale data rejected")
        return out
    if last.day != now_ist.date():
        out.status = "STALE"
        out.reasons.append(f"last candle is from {last.day}, not today "
                           f"{now_ist.date()} IST")
        return out

    for start, end in cfg.no_entry_windows:
        if start <= now_ist.time() < end:
            out.status = "WAIT"
            out.reasons.append(f"inside no-entry window {start}-{end} IST")
            return out
    if not calendar.is_market_open(now_ist):
        out.status = "WAIT"
        out.reasons.append("market not open (IST session 09:15-15:30)")
        return out

    trigger = tick_round(level + cfg.buffer_ticks * cfg.tick_inr,
                         cfg.tick_inr, "up")
    if last.close <= level:
        out.status = "WAIT"
        if last.high > level:
            out.reasons.append(
                f"wick above level {level:.2f} (high {last.high:.2f}) but "
                f"completed close {last.close:.2f} did not clear it: "
                "not a breakout")
        else:
            out.reasons.append(
                f"completed close {last.close:.2f} below level {level:.2f}")
        return out
    if last.close < trigger:
        out.status = "WAIT"
        out.reasons.append(
            f"close {last.close:.2f} above level but below trigger "
            f"{trigger:.2f} (level + {cfg.buffer_ticks} tick buffer)")
        return out

    baseline = volume_baseline
    if baseline is None and len(done) >= 3:
        prior = [b.volume for b in done[-11:-1]]
        baseline = sum(prior) / len(prior) if prior else None
    if not baseline:
        if cfg.volume_required:
            out.status = "WAIT"
            out.reasons.append("breakout close confirmed but volume "
                               "baseline unavailable: volume confirmation "
                               "unknown, WAIT")
            return out
        out.reasons.append("volume check disabled by config; baseline "
                           "unavailable, volume not assessed")
        baseline = None
    if baseline:
        out.rel_volume = round(last.volume / baseline, 2)
    if baseline and cfg.volume_required and \
            last.volume < cfg.volume_confirm_mult * baseline:
        out.status = "WAIT"
        out.reasons.append(
            f"close {last.close:.2f} above trigger {trigger:.2f} but volume "
            f"{out.rel_volume}x baseline < {cfg.volume_confirm_mult}x: "
            "unconfirmed breakout")
        return out

    out.status = "CONFIRMED"
    out.reasons.append(
        f"completed {cfg.timeframe_min}m candle closed {last.close:.2f} "
        f"above trigger {trigger:.2f} with volume {out.rel_volume}x "
        "baseline (trigger condition met; manual decision only)"
        if out.rel_volume is not None else
        f"above trigger {trigger:.2f} (volume check disabled; "
        "trigger condition met; manual decision only)")
    return out
