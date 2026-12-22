"""India-native shared foundations (Phase 3.1, SHADOW/research only).

Single home for Asia/Kolkata time handling, the NSE/BSE trading calendar,
tick-size rounding, the Indian transaction-cost model and a lightweight
bar type, so the Phase 3.1 modules (strategies, risk_v2, backtesting_v2,
news, alerts, fundamentals, corporate_actions) do not each re-implement
them. Concepts are independently implemented for this system; no upstream
code is copied. Nothing here places orders, holds credentials or logs in
anywhere: research proposals and information only.

Costs: V1 used a flat estimate (config/profile.yaml: 0.12% round trip +
0.03%/side slippage, in risk.py/backtest.py). IndianCostModel below breaks
that estimate into its Indian components (brokerage, STT, exchange
transaction charge, GST, SEBI fee, stamp duty, slippage) with
configurable rates. Defaults are *estimates* for research sizing, not a
contract note: verify against the broker's current tariff and the
exchange circulars before relying on them for money decisions.
"""
from __future__ import annotations

import dataclasses
import datetime as _dt
import math
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
DEFAULT_TICK_INR = 0.05
MARKET_OPEN = _dt.time(9, 15)
MARKET_CLOSE = _dt.time(15, 30)

# Known exchange holiday seeded per Phase 3.1 brief. This is NOT a complete
# official holiday list: callers must pass the full NSE/BSE holiday list for
# the year in question via MarketCalendar(holidays=...). Weekends are
# always non-trading; special sessions (e.g. Muhurat) are not modelled.
KNOWN_HOLIDAYS = frozenset({_dt.date(2026, 12, 25)})  # Christmas, market closed


def ensure_ist(when: _dt.datetime) -> _dt.datetime:
    """Aware datetime in IST. A naive datetime is assumed to already be IST
    (documented convention for manually supplied intraday bars)."""
    if when.tzinfo is None:
        return when.replace(tzinfo=IST)
    return when.astimezone(IST)


def now_ist() -> _dt.datetime:
    return _dt.datetime.now(IST)


@dataclasses.dataclass(frozen=True)
class MarketCalendar:
    """Weekday + supplied-holiday NSE/BSE calendar (Asia/Kolkata)."""
    holidays: frozenset = KNOWN_HOLIDAYS
    open_time: _dt.time = MARKET_OPEN
    close_time: _dt.time = MARKET_CLOSE

    def is_trading_day(self, day: _dt.date) -> bool:
        return day.weekday() < 5 and day not in self.holidays

    def next_trading_day(self, day: _dt.date) -> _dt.date:
        d = day + _dt.timedelta(days=1)
        while not self.is_trading_day(d):
            d += _dt.timedelta(days=1)
        return d

    def prev_trading_day(self, day: _dt.date) -> _dt.date:
        d = day - _dt.timedelta(days=1)
        while not self.is_trading_day(d):
            d -= _dt.timedelta(days=1)
        return d

    def is_market_open(self, when: _dt.datetime) -> bool:
        w = ensure_ist(when)
        return (self.is_trading_day(w.date())
                and self.open_time <= w.time() < self.close_time)

    def session_bounds(self, day: _dt.date):
        """(open, close) aware datetimes, or None on a non-trading day."""
        if not self.is_trading_day(day):
            return None
        return (_dt.datetime.combine(day, self.open_time, IST),
                _dt.datetime.combine(day, self.close_time, IST))


DEFAULT_CALENDAR = MarketCalendar()

# --- Sourced holiday file (Phase A) -------------------------------------------
# config/nse_holidays.json carries the official NSE trading-holiday list
# (CM segment) with source attribution and retrieval date. It is data, not
# code constants: refresh it from the official source per year. If the file
# is missing/unparseable the calendar falls back to KNOWN_HOLIDAYS only and
# says so via load_holiday_file()["status"] -- holidays are never invented.

def _holiday_file_path(path=None):
    import pathlib
    if path is not None:
        return pathlib.Path(path)
    return pathlib.Path(__file__).resolve().parents[2] / "config" / "nse_holidays.json"


def load_holiday_file(path=None) -> dict:
    """Holiday-file metadata + entries. Missing/bad file -> explicit
    UNAVAILABLE status with only the seeded known holiday, never a
    fabricated list."""
    import json
    p = _holiday_file_path(path)
    try:
        data = json.loads(p.read_text())
        holidays = data["holidays"]
        for h in holidays:
            _dt.date.fromisoformat(h["date"])  # validate, raise if bad
        return data
    except Exception as exc:
        return {"status": "UNAVAILABLE",
                "source": "",
                "detail": f"holiday file {p} unreadable ({exc}); "
                          "only seeded known holidays applied",
                "holidays": [{"date": d.isoformat(), "name": "Christmas"}
                             for d in sorted(KNOWN_HOLIDAYS)]}


def load_market_calendar(path=None) -> MarketCalendar:
    """MarketCalendar from the sourced holiday file (IST 09:15-15:30)."""
    data = load_holiday_file(path)
    holidays = frozenset(_dt.date.fromisoformat(h["date"])
                         for h in data["holidays"]) | KNOWN_HOLIDAYS
    return MarketCalendar(holidays=holidays)


def is_trading_day(day: _dt.date, calendar: MarketCalendar | None = None) -> bool:
    """Weekday and not an NSE holiday (sourced file by default)."""
    cal = calendar if calendar is not None else load_market_calendar()
    return cal.is_trading_day(day)


def tick_round(price: float, tick: float = DEFAULT_TICK_INR,
               mode: str = "nearest") -> float:
    """Round a price to the tick grid (default Rs 0.05, configurable per
    instrument/price band). mode: nearest | up | down. 'up'/'down' are for
    conservative stop/target placement, never for flattering a level."""
    if tick <= 0:
        raise ValueError("tick must be positive")
    units = price / tick
    if mode == "up":
        units = math.ceil(units - 1e-9)
    elif mode == "down":
        units = math.floor(units + 1e-9)
    elif mode == "nearest":
        units = round(units)
    else:
        raise ValueError(f"unknown tick_round mode {mode!r}")
    return round(units * tick, 10)


# --- Bars --------------------------------------------------------------------

@dataclasses.dataclass(frozen=True)
class Bar:
    """Lightweight OHLCV bar for Phase 3.1 modules. ``ts`` is the bar start
    (aware IST for intraday; a date is accepted for daily bars).
    ``completed=False`` marks the still-forming candle: pattern/entry logic
    must ignore it (completed-candle confirmation only). Identity/provenance
    for stored data remains market_data.OHLCVBar; coerce_bars accepts those
    too, so ingestion is not duplicated."""
    ts: _dt.datetime | _dt.date
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    symbol: str = ""
    completed: bool = True

    @property
    def day(self) -> _dt.date:
        return self.ts.date() if isinstance(self.ts, _dt.datetime) else self.ts


def coerce_bars(bars) -> list[Bar]:
    """Accept Bar / dict / market_data.OHLCVBar-like objects -> list[Bar]
    sorted by timestamp. Dict keys: ts|timestamp|date|trading_date,
    open/high/low/close/volume, optional symbol/completed."""
    out: list[Bar] = []
    for b in bars or []:
        if isinstance(b, Bar):
            out.append(b)
        elif isinstance(b, dict):
            ts = b.get("ts") or b.get("timestamp") or b.get("date") \
                or b.get("trading_date")
            out.append(Bar(ts=ts, open=float(b["open"]), high=float(b["high"]),
                           low=float(b["low"]), close=float(b["close"]),
                           volume=float(b.get("volume") or 0),
                           symbol=b.get("symbol", ""),
                           completed=bool(b.get("completed", True))))
        else:  # OHLCVBar or similar attribute object
            ts = getattr(b, "ts", None) or getattr(b, "trading_date", None)
            out.append(Bar(ts=ts, open=float(b.open), high=float(b.high),
                           low=float(b.low), close=float(b.close),
                           volume=float(getattr(b, "volume", 0) or 0),
                           symbol=getattr(b, "symbol", ""),
                           completed=bool(getattr(b, "completed", True))))
    return sorted(out, key=lambda x: (str(x.day), str(x.ts)))


def completed_bars(bars) -> list[Bar]:
    return [b for b in coerce_bars(bars) if b.completed]


# --- Small pure-python indicator helpers (causal; None = insufficient) -------
# indicators.py remains the pandas engine for V1 reports; these exist so the
# Phase 3.1 modules work on plain bar lists without a DataFrame round-trip.

def sma(values: list[float], period: int) -> float | None:
    if period <= 0 or len(values) < period:
        return None
    return sum(values[-period:]) / period


def ema_last(values: list[float], span: int) -> float | None:
    if span <= 0 or len(values) < span:
        return None
    k = 2 / (span + 1)
    e = sum(values[:span]) / span
    for v in values[span:]:
        e = v * k + e * (1 - k)
    return e


def rsi_last(closes: list[float], period: int = 14) -> float | None:
    if len(closes) <= period:
        return None
    gains = losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0.0)
        losses += max(-d, 0.0)
    gains /= period
    losses /= period
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains = (gains * (period - 1) + max(d, 0.0)) / period
        losses = (losses * (period - 1) + max(-d, 0.0)) / period
    if losses == 0:
        return 100.0 if gains > 0 else 50.0
    return 100 - 100 / (1 + gains / losses)


def atr_last(bars: list[Bar], period: int = 14) -> float | None:
    if len(bars) <= period:
        return None
    trs = []
    for i in range(1, len(bars)):
        pc = bars[i - 1].close
        trs.append(max(bars[i].high - bars[i].low,
                       abs(bars[i].high - pc), abs(bars[i].low - pc)))
    a = sum(trs[:period]) / period
    for tr in trs[period:]:
        a = (a * (period - 1) + tr) / period
    return a


# --- Indian transaction costs ------------------------------------------------

@dataclasses.dataclass(frozen=True)
class IndianCostModel:
    """Configurable Indian equity cost estimate (INR).

    Rates are fractions of turnover unless named _pct. Defaults are
    research estimates in the neighbourhood of discount-broker tariffs;
    they are NOT asserted as current official rates.
    """
    segment: str = "delivery"              # delivery | intraday
    brokerage_flat_per_side_inr: float = 20.0
    brokerage_pct_per_side: float = 0.03   # % of turnover, cap vs flat
    stt_delivery_pct_each_side: float = 0.1
    stt_intraday_pct_sell_side: float = 0.025
    exchange_txn_pct_per_side: float = 0.00297
    sebi_pct_per_side: float = 0.0001      # Rs 10 per crore
    stamp_delivery_pct_buy_side: float = 0.015
    stamp_intraday_pct_buy_side: float = 0.003
    gst_pct: float = 18.0                  # on brokerage+exchange+SEBI
    slippage_pct_per_side: float = 0.03    # matches V1 profile default
    dp_charge_inr: float = 15.34           # delivery sell only, per scrip
                                           # per sell day (Phase B; intraday
                                           # square-off has no DP debit)

    @classmethod
    def from_profile(cls, profile: dict | None, *,
                     segment: str = "delivery") -> "IndianCostModel":
        """Build from config/profile.yaml charges sections (Phase 3
        delivery `charges:` + Phase B `charges_intraday:`), so sizer,
        simulator and backtester share one rate source. Missing keys
        keep documented defaults; rates are estimates to verify against
        the broker contract note / exchange circulars."""
        profile = profile or {}
        d = profile.get("charges") or {}
        i = profile.get("charges_intraday") or {}
        kw = dict(segment=segment)
        if segment == "intraday":
            kw.update(
                brokerage_pct_per_side=i.get("brokerage_pct", 0.03),
                brokerage_flat_per_side_inr=i.get("brokerage_cap_inr", 20),
                stt_intraday_pct_sell_side=i.get("stt_pct_sell", 0.025),
                stamp_intraday_pct_buy_side=i.get("stamp_duty_pct_buy", 0.003),
                exchange_txn_pct_per_side=i.get("exchange_txn_pct", 0.00297),
                sebi_pct_per_side=i.get("sebi_pct", 0.0001),
                gst_pct=i.get("gst_pct", 18),
                dp_charge_inr=0.0,
                slippage_pct_per_side=i.get(
                    "slippage_pct_per_side",
                    d.get("slippage_pct_per_side", 0.05)))
        else:
            kw.update(
                brokerage_pct_per_side=d.get("brokerage_pct", 0.03),
                brokerage_flat_per_side_inr=d.get("brokerage_cap_inr", 20),
                stt_delivery_pct_each_side=d.get("stt_pct_buy", 0.1),
                stamp_delivery_pct_buy_side=d.get("stamp_duty_pct_buy", 0.015),
                exchange_txn_pct_per_side=d.get("exchange_txn_pct", 0.00375),
                sebi_pct_per_side=d.get("sebi_pct", 0.0001),
                gst_pct=d.get("gst_pct", 18),
                dp_charge_inr=d.get("dp_charge_inr", 15.34),
                slippage_pct_per_side=d.get("slippage_pct_per_side", 0.05))
        return cls(**kw)

    def _brokerage(self, turnover: float) -> float:
        return min(self.brokerage_flat_per_side_inr,
                   turnover * self.brokerage_pct_per_side / 100)

    def breakdown(self, quantity: int, buy_price: float,
                  sell_price: float) -> dict:
        """Full round-trip cost breakdown in INR for a long round trip."""
        if quantity < 0 or buy_price <= 0 or sell_price <= 0:
            raise ValueError("quantity >= 0 and prices > 0 required")
        buy_t, sell_t = quantity * buy_price, quantity * sell_price
        brokerage = self._brokerage(buy_t) + self._brokerage(sell_t)
        if self.segment == "intraday":
            stt = sell_t * self.stt_intraday_pct_sell_side / 100
            stamp = buy_t * self.stamp_intraday_pct_buy_side / 100
        else:
            stt = (buy_t + sell_t) * self.stt_delivery_pct_each_side / 100
            stamp = buy_t * self.stamp_delivery_pct_buy_side / 100
        exchange = (buy_t + sell_t) * self.exchange_txn_pct_per_side / 100
        sebi = (buy_t + sell_t) * self.sebi_pct_per_side / 100
        gst = (brokerage + exchange + sebi) * self.gst_pct / 100
        slippage = (buy_t + sell_t) * self.slippage_pct_per_side / 100
        dp = self.dp_charge_inr if (self.segment != "intraday"
                                    and sell_t > 0) else 0.0
        total = (brokerage + stt + exchange + sebi + stamp + gst
                 + slippage + dp)
        parts = {"brokerage_inr": brokerage, "stt_inr": stt,
                 "exchange_txn_inr": exchange, "sebi_fee_inr": sebi,
                 "stamp_duty_inr": stamp, "gst_inr": gst,
                 "dp_charge_inr": dp,
                 "slippage_inr": slippage}
        return {**{k: round(v, 2) for k, v in parts.items()},
                "total_inr": round(total, 2),
                "segment": self.segment,
                "basis": "ESTIMATE_configurable_rates_verify_broker_tariff"}

    def round_trip_cost_per_share(self, entry: float, quantity: int = 100,
                                  exit_price: float | None = None) -> float:
        """Per-share friction at a representative quantity (flat brokerage
        makes small quantities proportionally dearer — that is real)."""
        if quantity <= 0:
            quantity = 1
        total = self.breakdown(quantity, entry,
                               exit_price or entry)["total_inr"]
        return total / quantity

    def round_trip_pct(self, entry: float, quantity: int = 100) -> float:
        return self.round_trip_cost_per_share(entry, quantity) / entry * 100
