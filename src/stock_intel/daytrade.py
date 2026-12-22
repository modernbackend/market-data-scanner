"""Phase B: India day-trade modules (signals/research only).

Staged scanning, an IST 5-minute opening-range-breakout (ORB) entry
timer, and a historical replay ("time machine") over a stock's own
recent 5-minute bars. Concepts (staged scan, entry timing, replaying
past occurrences of a setup before trusting it) were inspired by the
MIT-licensed day-trader-skill project for the US market; no code,
names, text or thresholds were copied — everything here is written
independently for NSE/BSE, reusing this repo's provider interface
(market_data), entry confirmation (strategies.entry), calendar/costs
(india) and replay engine (backtesting_v2).

Nothing here places orders, holds credentials or logs in anywhere.
CONFIRMED means the trigger condition was met on completed candles;
the decision and any order are manual. Costs are configurable
estimates (india.IndianCostModel.from_profile), not a contract note.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

from .backtesting_v2.scenario_simulator import (SMALL_SAMPLE_N,
                                                SetupOccurrence,
                                                historical_replay)
from .india import (IST, IndianCostModel, MarketCalendar, completed_bars,
                    ensure_ist, load_market_calendar)
from .market_data import ProviderUnavailable
from .strategies.entry import EntryConfig, evaluate_entry

SESSION_OPEN = _dt.time(9, 15)
SESSION_CLOSE = _dt.time(15, 30)


@dataclasses.dataclass(frozen=True)
class DayTradeConfig:
    opening_range_minutes: int = 15
    bar_minutes: int = 5
    volume_required: bool = True
    volume_confirm_mult: float = 1.5
    no_new_entry_after: _dt.time = _dt.time(14, 30)   # IST, configurable
    flat_before_close_minutes: int = 15               # square-off guard
    target_r: float = 1.5
    min_avg_daily_volume: float = 100_000
    min_price_inr: float = 50.0
    top_n: int = 25
    replay_quantity: int = 100

    @classmethod
    def from_profile(cls, profile: dict | None) -> "DayTradeConfig":
        profile = profile or {}
        d = profile.get("daytrade") or {}
        f = profile.get("filters") or {}

        def _time(key, default):
            v = d.get(key)
            return _dt.time.fromisoformat(str(v)) if v else default

        return cls(
            opening_range_minutes=int(d.get("opening_range_minutes", 15)),
            bar_minutes=int(d.get("bar_minutes", 5)),
            volume_required=bool(d.get("volume_required", True)),
            volume_confirm_mult=float(d.get("volume_confirm_mult", 1.5)),
            no_new_entry_after=_time("no_new_entry_after_ist",
                                     _dt.time(14, 30)),
            flat_before_close_minutes=int(
                d.get("flat_before_close_minutes", 15)),
            target_r=float(d.get("target_r", 1.5)),
            min_avg_daily_volume=float(
                d.get("min_avg_daily_volume",
                      f.get("min_avg_daily_volume", 100_000))),
            min_price_inr=float(d.get("min_price_inr",
                                      f.get("min_price_inr", 50))),
            top_n=int(d.get("top_n", 25)),
            replay_quantity=int(d.get("replay_quantity", 100)))


def _cfg(profile, config):
    return config or DayTradeConfig.from_profile(profile)


# --- 6. Staged scanning -------------------------------------------------------
# Stage 1: instrument master + liquidity pre-filter (no provider calls).
# Stage 2: intersect with discovery candidates, rank by supplied score.
# Stage 3: fetch 5-minute bars ONLY for the top N. A provider failure is
# a recorded warning for that symbol, never a silent substitute source.

def staged_scan(master_rows, discovery, provider, *, day: _dt.date,
                top_n: int | None = None, profile: dict | None = None,
                config: DayTradeConfig | None = None,
                interval: str = "5m") -> dict:
    cfg = _cfg(profile, config)
    top_n = cfg.top_n if top_n is None else top_n
    warnings: list[str] = []
    exclusions: list[dict] = []

    eligible = {}
    for row in master_rows or []:
        sym = str(row.get("symbol") or "").upper()
        if not sym:
            continue
        reasons = []
        if row.get("tradable") is False or row.get("eligible") is False:
            reasons.append("not tradable/eligible in instrument master")
        vol = row.get("avg_daily_volume")
        if vol is None:
            reasons.append("avg_daily_volume unavailable (liquidity "
                           "unverified)")
        elif float(vol) < cfg.min_avg_daily_volume:
            reasons.append(f"illiquid: avg volume {float(vol):,.0f} < "
                           f"{cfg.min_avg_daily_volume:,.0f}")
        price = row.get("last_price")
        if price is not None and float(price) < cfg.min_price_inr:
            reasons.append(f"price {float(price):.2f} < "
                           f"{cfg.min_price_inr:.2f}")
        if reasons:
            exclusions.append({"symbol": sym, "reasons": reasons})
        else:
            eligible[sym] = row

    matched = []
    for cand in discovery or []:
        sym = str(cand.get("symbol") or "").upper()
        if sym in eligible:
            matched.append({**cand, "symbol": sym,
                            "exchange": eligible[sym].get("exchange", "NSE")})
        elif sym:
            exclusions.append({"symbol": sym, "reasons": [
                "discovery candidate failed stage-1 pre-filter or not "
                "in instrument master"]})
    matched.sort(key=lambda c: -float(c.get("score") or 0))

    candidates = []
    for cand in matched[:top_n]:
        sym = cand["symbol"]
        try:
            bars = provider.fetch_intraday(
                exchange=cand.get("exchange", "NSE"), symbol=sym,
                day=day, interval=interval)
        except ProviderUnavailable as exc:
            warnings.append(f"{sym}: provider bars UNAVAILABLE ({exc}); "
                            "no substitute source used")
            continue
        candidates.append({**cand, "bars": list(bars or []),
                           "bar_count": len(bars or [])})
    return {
        "day": str(day),
        "stages": {"master": len(master_rows or []),
                   "prefilter_pass": len(eligible),
                   "discovery": len(discovery or []),
                   "discovery_matched": len(matched),
                   "provider_fetched_top_n": min(top_n, len(matched)),
                   "candidates_with_bars": len(candidates)},
        "candidates": candidates,
        "exclusions": exclusions,
        "warnings": warnings,
        "note": "provider bars fetched only for top-N after master/"
                "liquidity pre-filter and discovery ranking",
    }


# --- 7. ORB entry timer -------------------------------------------------------

def _session_bars(bars, day):
    return [b for b in completed_bars(bars)
            if isinstance(b.ts, _dt.datetime) and b.day == day]


def opening_range_ist(bars, day: _dt.date,
                      minutes: int = 15) -> dict | None:
    """Opening range anchored at the 09:15 IST session open (not at the
    first supplied bar, so a late first bar cannot shift the range)."""
    start = _dt.datetime.combine(day, SESSION_OPEN, IST)
    end = start + _dt.timedelta(minutes=minutes)
    window = [b for b in _session_bars(bars, day)
              if start <= ensure_ist(b.ts) < end]
    if not window:
        return None
    return {"high": max(b.high for b in window),
            "low": min(b.low for b in window),
            "minutes": minutes, "bars": len(window), "day": str(day),
            "complete": ensure_ist(window[-1].ts)
            + _dt.timedelta(minutes=5) >= end}


def orb_timer(symbol: str, bars, *, now: _dt.datetime,
              profile: dict | None = None,
              config: DayTradeConfig | None = None,
              calendar: MarketCalendar | None = None) -> dict:
    """ORB lifecycle for one symbol/session. Statuses: CONFIRMED | WAIT |
    NO_NEW_ENTRY | FLAT_BEFORE_CLOSE | REJECT | STALE. Reuses
    strategies.entry.evaluate_entry for completed-candle confirmation."""
    cfg = _cfg(profile, config)
    cal = calendar or load_market_calendar()
    now_ist = ensure_ist(now)
    day = now_ist.date()
    out = {"symbol": symbol, "status": "WAIT", "reasons": [],
           "evaluated_at_ist": now_ist.isoformat(),
           "opening_range": None, "entry_reference": None,
           "stop_loss": None, "target": None,
           "manual_execution_only": True}

    flat_from = (_dt.datetime.combine(day, SESSION_CLOSE, IST)
                 - _dt.timedelta(minutes=cfg.flat_before_close_minutes))
    if cal.is_trading_day(day) and now_ist >= flat_from:
        out["status"] = "FLAT_BEFORE_CLOSE"
        out["reasons"].append(
            f"{now_ist.time()} IST is inside the flat-before-close guard "
            f"(from {flat_from.time()} IST): no new entries; any open "
            "intraday position should be squared off manually")
        return out
    if not cal.is_trading_day(day):
        out["status"] = "REJECT"
        out["reasons"].append(f"{day} is not an NSE/BSE trading day")
        return out

    orng = opening_range_ist(bars, day, cfg.opening_range_minutes)
    out["opening_range"] = orng
    if orng is None:
        out["status"] = "STALE"
        out["reasons"].append("no completed opening-range candles "
                              "supplied for today (IST)")
        return out
    range_end = (_dt.datetime.combine(day, SESSION_OPEN, IST)
                 + _dt.timedelta(minutes=cfg.opening_range_minutes))
    if now_ist < range_end:
        out["reasons"].append(
            f"opening range still forming until {range_end.time()} IST")
        return out
    if now_ist.time() >= cfg.no_new_entry_after:
        out["status"] = "NO_NEW_ENTRY"
        out["reasons"].append(
            f"past configurable no-new-entry cutoff "
            f"{cfg.no_new_entry_after} IST")
        return out

    entry_cfg = EntryConfig(
        timeframe_min=cfg.bar_minutes,
        volume_confirm_mult=cfg.volume_confirm_mult,
        volume_required=cfg.volume_required,
        no_entry_windows=((cfg.no_new_entry_after, SESSION_CLOSE),))
    assessment = evaluate_entry(symbol, bars, orng["high"], now=now_ist,
                                config=entry_cfg, calendar=cal)
    out["status"] = assessment.status
    out["reasons"] = assessment.reasons
    out["rel_volume"] = assessment.rel_volume
    if assessment.status == "CONFIRMED":
        entry = assessment.last_completed_close
        stop = orng["low"]
        if entry and stop < entry:
            out["entry_reference"] = round(entry, 2)
            out["stop_loss"] = round(stop, 2)
            out["target"] = round(entry + cfg.target_r * (entry - stop), 2)
            out["reasons"].append(
                f"reference levels only (manual decision): entry ~"
                f"{entry:.2f}, stop at opening-range low {stop:.2f}, "
                f"target {cfg.target_r}R; costs/slippage not included "
                "in levels — see IndianCostModel intraday")
    return out


# --- 8. Time Machine replay ---------------------------------------------------
# Find past occurrences of the same ORB setup in the stock's OWN recent
# 5-minute bars and replay them through backtesting_v2.historical_replay
# (stop-before-target same bar, gap fills at open, intraday costs incl.
# slippage). Entry is the open of the bar AFTER the breakout close:
# no look-ahead. Odds are descriptive history, not a forecast.

def find_orb_occurrences(bars, cfg: DayTradeConfig) -> tuple[list, list]:
    done = [b for b in completed_bars(bars)
            if isinstance(b.ts, _dt.datetime)]
    by_day: dict[_dt.date, list] = {}
    for idx, b in enumerate(done):
        by_day.setdefault(b.day, []).append((idx, b))
    occurrences = []
    for day in sorted(by_day):
        orng = opening_range_ist(done, day, cfg.opening_range_minutes)
        if not orng or not orng["complete"]:
            continue
        range_end = (_dt.datetime.combine(day, SESSION_OPEN, IST)
                     + _dt.timedelta(minutes=cfg.opening_range_minutes))
        cutoff = _dt.datetime.combine(day, cfg.no_new_entry_after, IST)
        day_bars = by_day[day]
        for pos, (idx, b) in enumerate(day_bars):
            ts = ensure_ist(b.ts)
            if ts < range_end or ts >= cutoff:
                continue
            if b.close <= orng["high"]:
                continue
            if cfg.volume_required:
                prior = [x.volume for _, x in day_bars[:pos]]
                if not prior:
                    break
                baseline = sum(prior[-10:]) / len(prior[-10:])
                if baseline and b.volume < cfg.volume_confirm_mult * baseline:
                    continue
            if pos + 1 >= len(day_bars):
                break          # no next bar same session: no entry
            entry_idx, entry_bar = day_bars[pos + 1]
            entry, stop = entry_bar.open, orng["low"]
            if stop >= entry:
                break
            occurrences.append(SetupOccurrence(
                symbol=b.symbol or "", entry_index=entry_idx, stop=stop,
                target=entry + cfg.target_r * (entry - stop)))
            break              # first breakout per session only
    return done, occurrences


def time_machine(symbol: str, bars, *, profile: dict | None = None,
                 config: DayTradeConfig | None = None) -> dict:
    cfg = _cfg(profile, config)
    done, occurrences = find_orb_occurrences(bars, cfg)
    for occ in occurrences:
        object.__setattr__(occ, "symbol", symbol)
    cm = IndianCostModel.from_profile(profile, segment="intraday")
    # Replay each occurrence capped at its own session end: an intraday
    # trade is flat before close, never carried into the next session.
    all_trades, outcomes = [], {}
    for occ in occurrences:
        entry_day = done[occ.entry_index].day
        remaining = sum(1 for b in done[occ.entry_index:]
                        if b.day == entry_day)
        replay = historical_replay(
            {symbol: done}, [occ], max_hold_bars=max(remaining, 1),
            cost_model=cm, quantity=cfg.replay_quantity)
        all_trades += replay["trades"]
        for k, v in replay["outcomes"].items():
            outcomes[k] = outcomes.get(k, 0) + v
    trades = [t for t in all_trades if t["r"] is not None]
    n = len(trades)
    wins = sum(1 for t in trades if t["r"] > 0)
    odds = round(100 * wins / n, 1) if n else None
    avg_r = round(sum(t["r"] for t in trades) / n, 3) if n else None
    if n < SMALL_SAMPLE_N:
        verdict = (f"INSUFFICIENT SAMPLE (n={n} < {SMALL_SAMPLE_N}): "
                   "no edge claimed; odds are descriptive only and "
                   "unreliable at this sample size")
    elif avg_r is not None and avg_r > 0:
        verdict = (f"historical sample n={n} net-positive after intraday "
                   "costs; still not proof of a future edge — paper-"
                   "trade before trusting it")
    else:
        verdict = (f"historical sample n={n} net-negative/flat after "
                   "intraday costs; setup not supported by this "
                   "stock's own history")
    return {
        "symbol": symbol, "setup": f"ORB{cfg.opening_range_minutes} "
        f"long, target {cfg.target_r}R, stop at range low",
        "sample_size": n, "wins": wins, "odds_win_pct": odds,
        "avg_net_r": avg_r, "outcomes": outcomes,
        "cost_basis": "IndianCostModel intraday estimate incl. "
        f"slippage; quantity {cfg.replay_quantity}; DP not applicable",
        "verdict": verdict, "trades": trades,
        "note": "replay of past occurrences on supplied bars; entry at "
                "next bar open after breakout close (no look-ahead); "
                "not a forecast, no profitability claimed",
    }
