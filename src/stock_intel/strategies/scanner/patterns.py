"""Pattern scanner (Phase 3.1): ORB, 20-day breakout, trend continuation,
bull flag, moving-average reclaim, oversold bounce, volume confirmation.

Rules enforced by construction:
- Completed candles only: a still-forming last bar never confirms a setup.
- A wick above a level is not a breakout: the completed close must clear it.
- Intraday (ORB) and swing (daily patterns) candidates are labelled and
  never blended into one score.
- Liquidity gates (price, average volume, turnover) reject illiquid names
  visibly (REJECT with evidence), never silently drop them.
- Regime is an input (Phase 3 analytics label); adverse regimes downgrade
  CANDIDATE -> WAIT with the reason in evidence. Regime never creates a
  candidate on its own.
- Candidate != BUY. Statuses: CANDIDATE / WAIT / REJECT only.
Prices are whatever the caller supplies (raw or explicitly adjusted);
this module never adjusts them.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt

from ...india import Bar, completed_bars, ema_last, ensure_ist, rsi_last, sma

STATUS_RANK = {"REJECT": 0, "WAIT": 1, "CANDIDATE": 2}
ADVERSE_REGIMES = {"BEARISH", "HIGH_VOLATILITY_STRESS"}


@dataclasses.dataclass(frozen=True)
class ScannerConfig:
    min_price_inr: float = 50.0            # V1 filter default
    min_avg_daily_volume: float = 100_000  # V1 filter default
    min_avg_turnover_inr: float = 5_000_000  # Rs 50 lakh/day
    volume_confirm_mult: float = 1.5       # vs 20d average volume
    orb_minutes: int = 15
    breakout_lookback: int = 20


@dataclasses.dataclass
class Candidate:
    symbol: str
    pattern: str
    style: str                  # intraday | swing
    status: str                 # CANDIDATE | WAIT | REJECT (never BUY)
    evidence: list[str]
    metrics: dict
    reference_level: float | None = None
    regime: str = "UNAVAILABLE"
    as_of: str = ""

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


def volume_confirmation(bars: list[Bar], mult: float = 1.5,
                        lookback: int = 20) -> dict:
    """Latest completed bar volume vs prior-`lookback` average."""
    done = completed_bars(bars)
    if len(done) < 6:
        return {"confirmed": False, "rel_volume": None,
                "reason": "insufficient volume history"}
    prior = [b.volume for b in done[-(lookback + 1):-1]]
    avg = sum(prior) / len(prior) if prior else 0
    if avg <= 0:
        return {"confirmed": False, "rel_volume": None,
                "reason": "zero average volume"}
    rel = done[-1].volume / avg
    return {"confirmed": rel >= mult, "rel_volume": round(rel, 2),
            "avg_volume": round(avg), "reason": f"rel volume {rel:.2f}x"}


def _liquidity_gate(daily: list[Bar], cfg: ScannerConfig) -> list[str]:
    """Failures list; empty = pass. Missing history is a failure, said so."""
    fails = []
    if len(daily) < 21:
        return [f"insufficient daily history ({len(daily)} bars, need 21+)"]
    last = daily[-1]
    if last.close < cfg.min_price_inr:
        fails.append(f"price Rs{last.close:.2f} below Rs{cfg.min_price_inr:.0f} gate")
    avg_vol = sma([b.volume for b in daily], 20) or 0
    if avg_vol < cfg.min_avg_daily_volume:
        fails.append(f"20d avg volume {avg_vol:,.0f} below "
                     f"{cfg.min_avg_daily_volume:,.0f} gate")
    turnover = avg_vol * last.close
    if turnover < cfg.min_avg_turnover_inr:
        fails.append(f"20d avg turnover Rs{turnover:,.0f} below "
                     f"Rs{cfg.min_avg_turnover_inr:,.0f} gate")
    return fails


def _finish(c: Candidate, regime: str) -> Candidate:
    c.regime = regime or "UNAVAILABLE"
    if c.status == "CANDIDATE" and c.regime in ADVERSE_REGIMES \
            and c.pattern != "oversold_bounce":
        c.status = "WAIT"
        c.evidence.append(f"downgraded: regime {c.regime} is adverse for "
                          "long breakouts; wait for regime/entry confirmation")
    elif c.regime == "UNAVAILABLE":
        c.evidence.append("regime context UNAVAILABLE (not assumed bullish)")
    return c


def _swing_patterns(symbol, daily, cfg, regime) -> list[Candidate]:
    closes = [b.close for b in daily]
    last, prev = daily[-1], daily[-2]
    vol = volume_confirmation(daily, cfg.volume_confirm_mult)
    out: list[Candidate] = []
    as_of = str(last.day)

    def add(pattern, status, evidence, metrics, level=None):
        out.append(_finish(Candidate(
            symbol, pattern, "swing", status, evidence,
            {**metrics, "rel_volume": vol["rel_volume"],
             "volume_confirmed": vol["confirmed"]},
            level, as_of=as_of), regime))

    # 20-day breakout: completed close above prior-20d high (wick != break)
    lb = cfg.breakout_lookback
    if len(daily) > lb:
        prior_high = max(b.high for b in daily[-(lb + 1):-1])
        if last.close > prior_high:
            add("breakout_20d",
                "CANDIDATE" if vol["confirmed"] else "WAIT",
                [f"completed close {last.close:.2f} above prior {lb}d high "
                 f"{prior_high:.2f}", vol["reason"]]
                + ([] if vol["confirmed"] else
                   ["no volume confirmation: WAIT, not a candidate yet"]),
                {"prior_high": round(prior_high, 2), "close": last.close},
                prior_high)
        elif last.high > prior_high:
            add("breakout_20d", "WAIT",
                [f"wick above prior {lb}d high {prior_high:.2f} but close "
                 f"{last.close:.2f} did not clear it: not a breakout"],
                {"prior_high": round(prior_high, 2), "close": last.close},
                prior_high)

    ema20, ema50 = ema_last(closes, 20), ema_last(closes, 50)
    ema20_prev = ema_last(closes[:-1], 20)

    # Trend continuation: uptrend, orderly proximity to EMA20, rising close
    if ema20 and ema50 and last.close > ema20 > ema50 \
            and 0 < (last.close / ema20 - 1) * 100 <= 4 \
            and last.close > prev.close:
        add("trend_continuation", "CANDIDATE" if vol["confirmed"] else "WAIT",
            [f"close {last.close:.2f} > EMA20 {ema20:.2f} > EMA50 {ema50:.2f}",
             f"extension above EMA20 {(last.close/ema20-1)*100:.1f}% (<=4%)",
             vol["reason"]],
            {"ema20": round(ema20, 2), "ema50": round(ema50, 2)}, ema20)

    # Bull flag: sharp pole then tight consolidation holding up
    if len(daily) >= 12:
        pole = daily[-9:-4]           # 5 sessions ending 4 bars ago
        flag = daily[-4:]
        pole_gain = (pole[-1].close / pole[0].close - 1) * 100
        flag_range = (max(b.high for b in flag)
                      / min(b.low for b in flag) - 1) * 100
        flag_high = max(b.high for b in flag[:-1])
        if pole_gain >= 8 and flag_range <= 5 \
                and min(b.low for b in flag) > pole[0].close:
            broke = last.close > flag_high
            add("bull_flag",
                "CANDIDATE" if broke and vol["confirmed"] else "WAIT",
                [f"pole +{pole_gain:.1f}% over 5 sessions",
                 f"flag range {flag_range:.1f}% over 4 sessions",
                 (f"completed close {last.close:.2f} above flag high "
                  f"{flag_high:.2f}" if broke else
                  f"still consolidating below flag high {flag_high:.2f}"),
                 vol["reason"]],
                {"pole_gain_pct": round(pole_gain, 1),
                 "flag_range_pct": round(flag_range, 1)}, flag_high)

    # MA reclaim: was below EMA20, completed close back above it
    if ema20 and ema20_prev and prev.close < ema20_prev \
            and last.close > ema20:
        add("ma_reclaim", "CANDIDATE" if vol["confirmed"] else "WAIT",
            [f"prev close {prev.close:.2f} below EMA20 {ema20_prev:.2f}; "
             f"completed close {last.close:.2f} reclaimed EMA20 {ema20:.2f}",
             vol["reason"]],
            {"ema20": round(ema20, 2)}, ema20)

    # Oversold bounce: RSI was oversold recently, price turning up
    rsi_now = rsi_last(closes)
    rsi_recent = [rsi_last(closes[:i]) for i in range(len(closes) - 5,
                                                      len(closes))]
    rsi_min = min([r for r in rsi_recent if r is not None], default=None)
    if rsi_now is not None and rsi_min is not None and rsi_min < 30 \
            and last.close > prev.high and rsi_now > rsi_min:
        add("oversold_bounce", "WAIT",
            [f"RSI14 troughed at {rsi_min:.0f} (<30), now {rsi_now:.0f}",
             f"close {last.close:.2f} above prior high {prev.high:.2f}",
             "counter-trend by construction: WAIT for entry confirmation, "
             "smaller size if ever taken"],
            {"rsi14": round(rsi_now, 1), "rsi_min_5d": round(rsi_min, 1)},
            prev.high)
    return out


def _orb_pattern(symbol, intraday, cfg, regime) -> list[Candidate]:
    done = [b for b in completed_bars(intraday)
            if isinstance(b.ts, _dt.datetime)]
    if len(done) < 3:
        return []
    day = done[-1].day
    today = [b for b in done if b.day == day]
    if len(today) < 3:
        return []
    open_ts = ensure_ist(today[0].ts)
    or_end = open_ts + _dt.timedelta(minutes=cfg.orb_minutes)
    opening = [b for b in today if ensure_ist(b.ts) < or_end]
    after = [b for b in today if ensure_ist(b.ts) >= or_end]
    if not opening or not after:
        return []
    or_high = max(b.high for b in opening)
    or_low = min(b.low for b in opening)
    last = after[-1]
    or_avg_vol = (sum(b.volume for b in opening) / len(opening)) or 0
    rel = last.volume / or_avg_vol if or_avg_vol else None
    vol_ok = rel is not None and rel >= cfg.volume_confirm_mult
    base = {"or_high": round(or_high, 2), "or_low": round(or_low, 2),
            "or_minutes": cfg.orb_minutes,
            "rel_volume_vs_or": round(rel, 2) if rel else None}
    if last.close > or_high:
        c = Candidate(symbol, "orb_breakout", "intraday",
                      "CANDIDATE" if vol_ok else "WAIT",
                      [f"completed candle close {last.close:.2f} above "
                       f"{cfg.orb_minutes}m opening-range high {or_high:.2f}",
                       f"volume vs OR average: "
                       f"{rel:.2f}x" if rel else "OR volume unavailable"]
                      + ([] if vol_ok else
                         ["no volume confirmation: WAIT"]),
                      base, or_high, as_of=str(day))
        return [_finish(c, regime)]
    if last.high > or_high:
        c = Candidate(symbol, "orb_breakout", "intraday", "WAIT",
                      [f"wick above OR high {or_high:.2f}, close "
                       f"{last.close:.2f} did not clear it: not a breakout"],
                      base, or_high, as_of=str(day))
        return [_finish(c, regime)]
    return []


def scan_symbol(symbol: str, daily_bars, intraday_bars=None,
                regime: str = "UNAVAILABLE",
                config: ScannerConfig | None = None) -> list[Candidate]:
    """Scan one symbol. Daily patterns need completed daily bars; ORB needs
    completed intraday bars with timestamps. Liquidity failure turns any
    pattern found into REJECT (visible, with reasons)."""
    cfg = config or ScannerConfig()
    daily = completed_bars(daily_bars)
    found = _swing_patterns(symbol, daily, cfg, regime) if len(daily) >= 21 \
        else []
    if intraday_bars:
        found += _orb_pattern(symbol, intraday_bars, cfg, regime)
    fails = _liquidity_gate(daily, cfg) if daily else \
        ["no daily bars supplied: liquidity unverified"]
    if fails:
        for c in found:
            if c.status != "REJECT":
                c.status = "REJECT"
                c.evidence.append("liquidity gate REJECT: " + "; ".join(fails))
        if not found:
            found = [_finish(Candidate(
                symbol, "liquidity_gate", "swing", "REJECT",
                ["liquidity gate REJECT: " + "; ".join(fails)], {}), regime)]
    return dedupe_candidates(found)


def dedupe_candidates(candidates: list[Candidate]) -> list[Candidate]:
    """One row per (symbol, pattern, style): keep the strongest status,
    merge evidence. Prevents the same setup being counted twice."""
    best: dict[tuple, Candidate] = {}
    for c in candidates:
        key = (c.symbol, c.pattern, c.style)
        if key not in best:
            best[key] = c
            continue
        keep, drop = (c, best[key]) if STATUS_RANK[c.status] \
            > STATUS_RANK[best[key].status] else (best[key], c)
        for e in drop.evidence:
            if e not in keep.evidence:
                keep.evidence.append(e)
        best[key] = keep
    return sorted(best.values(),
                  key=lambda c: (-STATUS_RANK[c.status], c.symbol, c.pattern))


def scan_universe(bars_by_symbol: dict, intraday_by_symbol: dict | None = None,
                  regime: str = "UNAVAILABLE",
                  config: ScannerConfig | None = None) -> list[Candidate]:
    intraday_by_symbol = intraday_by_symbol or {}
    out: list[Candidate] = []
    for symbol, bars in bars_by_symbol.items():
        out += scan_symbol(symbol, bars, intraday_by_symbol.get(symbol),
                           regime=regime, config=config)
    return dedupe_candidates(out)
