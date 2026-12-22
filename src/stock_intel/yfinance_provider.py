"""Phase A: Yahoo Finance (yfinance-style) market-data provider.

Tier-3 source, labelled as such on every record: unofficial, delayed,
no SLA, terms of the upstream source apply. It exists to fill history /
benchmark gaps for research signals; official exchange EOD remains the
verified source and discrepancies against it are flagged, never hidden.
Signals only: no orders, no credentials, no login, no hardcoded equity
symbols (tickers are mapped dynamically from caller-supplied symbols;
the only constant is the NIFTY 50 index identifier ^NSEI).

Transport: if the optional ``yfinance`` package is installed it is used;
otherwise a stdlib (urllib) call to Yahoo's public chart endpoint
returns the same payload shape. Either way the parser below is the
single normalisation path. Tests inject a mock transport and run fully
offline on synthetic payloads.

Adjusted prices: when the payload carries ``adjclose``, the ratio
``adjclose / close`` scales open/high/low/close, ``adjusted_close`` is
set and ``adjustment_status="ADJUSTED"``. Volume is not adjusted. When
adjclose is absent the raw prices are kept with
``adjustment_status="UNKNOWN"`` -- adjustment is never invented.
Note the consequence for discrepancy checks vs unadjusted exchange EOD:
recent bars normally have ratio ~1, older bars around corporate actions
can legitimately differ and will be flagged for review, not silently
accepted.

Failure honesty: transport failures retry with backoff (except HTTP
403/429, which are hard stops for this provider), then raise
ProviderUnavailable and record a warning on ``self.warnings``. There is
no silent fallback to another source or to stale/fabricated data; the
SQLite cache is only ever data previously fetched from this same
source, keyed by exact ticker/interval/range, with a TTL.

Design note: the offline-fixture / partial-result-honesty approach is
inspired by general practice reviewed in
docs/research/day-trader-skill-integration-assessment.md. This module
is an independent implementation: no upstream code, names, text or
thresholds are copied.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import pathlib
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
import warnings as _warnings

from .india import IST, MarketCalendar, load_market_calendar
from .market_data import (DataStatus, MarketDataProvider, OHLCVBar,
                          ProviderCapability, ProviderUnavailable, Quote)

BENCHMARK_TICKER = "^NSEI"  # NIFTY 50 index identifier (not an equity)
BENCHMARK_LABEL = "NIFTY 50 (^NSEI, yfinance unofficial delayed)"
SOURCE_LABEL = "yfinance tier3 unofficial delayed"
_EXCHANGE_SUFFIX = {"NSE": ".NS", "BSE": ".BO"}


class TransportError(RuntimeError):
    """Transport-level failure. status_code 403/429 = hard stop."""

    def __init__(self, message, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def ticker_for(symbol: str, exchange: str) -> str:
    """Dynamic Yahoo ticker mapping. Index identifiers (^...) and
    already-suffixed tickers pass through; equities get .NS/.BO."""
    sym = str(symbol).strip().upper()
    if not sym:
        raise ValueError("empty symbol")
    if sym.startswith("^") or sym.endswith((".NS", ".BO")):
        return sym
    suffix = _EXCHANGE_SUFFIX.get(str(exchange).strip().upper())
    if suffix is None:
        raise ValueError(f"unsupported exchange {exchange!r} for Yahoo mapping")
    return sym + suffix


def _default_transport(ticker, start, end, interval):
    """yfinance if installed, else stdlib Yahoo chart endpoint.

    Both return the chart-API payload dict the parser consumes. This is
    the only network path in the module and it is never used in tests.
    """
    try:
        import yfinance  # optional dependency, documented in requirements
    except ImportError:
        yfinance = None
    if yfinance is not None:
        hist = yfinance.Ticker(ticker).history(
            start=start.isoformat(),
            end=(end + _dt.timedelta(days=1)).isoformat(),
            interval=interval, auto_adjust=False)
        if hist is None or len(hist) == 0:
            raise TransportError(f"yfinance returned no rows for {ticker}")
        ts, quote, adj = [], {"open": [], "high": [], "low": [],
                              "close": [], "volume": []}, []
        for idx, row in hist.iterrows():
            ts.append(int(idx.timestamp()))
            for key, col in (("open", "Open"), ("high", "High"),
                             ("low", "Low"), ("close", "Close"),
                             ("volume", "Volume")):
                v = row.get(col)
                quote[key].append(None if v is None or
                                  (isinstance(v, float) and math.isnan(v))
                                  else float(v))
            adj.append(float(row["Adj Close"])
                       if "Adj Close" in hist.columns else None)
        indicators = {"quote": [quote]}
        if any(a is not None for a in adj):
            indicators["adjclose"] = [{"adjclose": adj}]
        return {"chart": {"result": [{"meta": {}, "timestamp": ts,
                                      "indicators": indicators}],
                          "error": None}}
    period1 = int(_dt.datetime.combine(start, _dt.time.min, IST).timestamp())
    period2 = int(_dt.datetime.combine(
        end + _dt.timedelta(days=1), _dt.time.min, IST).timestamp())
    qs = urllib.parse.urlencode({"period1": period1, "period2": period2,
                                 "interval": interval,
                                 "events": "div,splits"})
    url = ("https://query1.finance.yahoo.com/v8/finance/chart/"
           + urllib.parse.quote(ticker, safe="") + "?" + qs)
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0 (research; throttled)",
                      "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise TransportError(f"Yahoo chart HTTP {exc.code} for {ticker}",
                             status_code=exc.code) from exc
    except Exception as exc:
        raise TransportError(f"Yahoo chart fetch failed for {ticker}: {exc}") from exc


class YFinanceProvider(MarketDataProvider):
    """MarketDataProvider over Yahoo Finance (tier3 unofficial delayed)."""

    name = "yfinance"
    kind = "tier3-unofficial-delayed"

    def __init__(self, *, cache_path=None, transport=None,
                 min_interval_seconds: float = 1.0, max_retries: int = 2,
                 backoff_base_seconds: float = 1.0,
                 cache_ttl_hours: float = 12.0,
                 sleep=time.sleep, clock=time.monotonic, now=None):
        self.cache_path = pathlib.Path(cache_path) if cache_path else None
        self.transport = transport or _default_transport
        self.min_interval_seconds = float(min_interval_seconds)
        self.max_retries = int(max_retries)
        self.backoff_base_seconds = float(backoff_base_seconds)
        self.cache_ttl = _dt.timedelta(hours=float(cache_ttl_hours))
        self._sleep = sleep
        self._clock = clock
        self._now = now or (lambda: _dt.datetime.now(IST))
        self._last_call_at: float | None = None
        self.warnings: list[str] = []
        self.last_quality: dict = {}

    # -- cache (own table; exact ticker/interval/range key) ------------------
    def _cache_connect(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.cache_path)
        con.execute(
            "CREATE TABLE IF NOT EXISTS yfinance_cache ("
            "ticker TEXT, interval TEXT, start_date TEXT, end_date TEXT, "
            "payload TEXT, retrieved_at TEXT, "
            "PRIMARY KEY (ticker, interval, start_date, end_date))")
        return con

    def _cache_get(self, ticker, interval, start, end):
        if self.cache_path is None:
            return None
        con = self._cache_connect()
        try:
            row = con.execute(
                "SELECT payload, retrieved_at FROM yfinance_cache WHERE "
                "ticker=? AND interval=? AND start_date=? AND end_date=?",
                (ticker, interval, start.isoformat(), end.isoformat())).fetchone()
        finally:
            con.close()
        if not row:
            return None
        retrieved = _dt.datetime.fromisoformat(row[1])
        if self._now() - retrieved > self.cache_ttl:
            return None  # expired: refetch, never serve stale silently
        return json.loads(row[0])

    def _cache_put(self, ticker, interval, start, end, payload):
        if self.cache_path is None:
            return
        con = self._cache_connect()
        try:
            con.execute(
                "INSERT OR REPLACE INTO yfinance_cache VALUES (?,?,?,?,?,?)",
                (ticker, interval, start.isoformat(), end.isoformat(),
                 json.dumps(payload), self._now().isoformat()))
            con.commit()
        finally:
            con.close()

    # -- transport with throttle + retry --------------------------------------
    def _fetch_payload(self, ticker, start, end, interval):
        cached = self._cache_get(ticker, interval, start, end)
        if cached is not None:
            return cached
        attempt = 0
        while True:
            if self._last_call_at is not None and self.min_interval_seconds > 0:
                wait = self.min_interval_seconds - (self._clock() - self._last_call_at)
                if wait > 0:
                    self._sleep(wait)
            self._last_call_at = self._clock()
            try:
                payload = self.transport(ticker, start, end, interval)
                break
            except Exception as exc:
                status = getattr(exc, "status_code", None)
                if status in (403, 429):
                    self._record_failure(ticker, exc)
                    raise ProviderUnavailable(
                        f"{SOURCE_LABEL}: {ticker} UNAVAILABLE "
                        f"(HTTP {status}, hard stop, not retried)") from exc
                if attempt >= self.max_retries:
                    self._record_failure(ticker, exc)
                    raise ProviderUnavailable(
                        f"{SOURCE_LABEL}: {ticker} UNAVAILABLE after "
                        f"{attempt + 1} attempt(s): {exc}") from exc
                self._sleep(self.backoff_base_seconds * (2 ** attempt))
                attempt += 1
        self._cache_put(ticker, interval, start, end, payload)
        return payload

    def _record_failure(self, ticker, exc):
        msg = (f"{SOURCE_LABEL}: {ticker} fetch FAILED, data UNAVAILABLE "
               f"({exc}); no fallback substituted")
        self.warnings.append(msg)
        _warnings.warn(msg, stacklevel=3)

    # -- parsing / quality ------------------------------------------------------
    def _parse(self, payload, *, exchange, symbol, interval):
        try:
            result = payload["chart"]["result"][0]
            timestamps = result["timestamp"]
            quote = result["indicators"]["quote"][0]
        except Exception as exc:
            self._record_failure(symbol, exc)
            raise ProviderUnavailable(
                f"{SOURCE_LABEL}: {symbol} UNAVAILABLE, unparseable "
                f"payload ({exc})") from exc
        adj_list = None
        try:
            adj_list = result["indicators"]["adjclose"][0]["adjclose"]
        except Exception:
            adj_list = None
        quality = {"rows_seen": len(timestamps), "rows_kept": 0,
                   "dropped_zero_volume": 0, "dropped_bad_price": 0,
                   "ticker": ticker_for(symbol, exchange)}
        bars, retrieved = [], self._now()
        for i, ts in enumerate(timestamps):
            def val(key):
                seq = quote.get(key) or []
                v = seq[i] if i < len(seq) else None
                return float(v) if v is not None else None
            o, h, lo, c, vol = (val("open"), val("high"), val("low"),
                                val("close"), val("volume"))
            prices = [o, h, lo, c]
            if any(v is None or not math.isfinite(v) or v <= 0 for v in prices):
                quality["dropped_bad_price"] += 1
                continue
            if vol is None or not math.isfinite(vol) or vol <= 0:
                quality["dropped_zero_volume"] += 1
                continue
            adj = None
            if adj_list is not None and i < len(adj_list) and adj_list[i]:
                adj = float(adj_list[i])
            if adj is not None and adj > 0 and c > 0:
                ratio = adj / c
                o, h, lo, c = o * ratio, h * ratio, lo * ratio, adj
                status_adj, adjusted_close = "ADJUSTED", adj
            else:
                status_adj, adjusted_close = "UNKNOWN", None
            when = _dt.datetime.fromtimestamp(ts, IST)
            flags = (f"bar_ts:{when.isoformat()}",) if interval != "1d" else ()
            bars.append(OHLCVBar(
                exchange=str(exchange).upper(), trading_date=when.date(),
                open=o, high=h, low=lo, close=c, volume=vol,
                source=SOURCE_LABEL, retrieved_at=retrieved,
                symbol=str(symbol).strip().upper().removesuffix(".NS")
                .removesuffix(".BO"),
                adjusted_close=adjusted_close,
                adjustment_status=status_adj, interval=interval,
                status=DataStatus.SECONDARY, flags=flags))
        quality["rows_kept"] = len(bars)
        self.last_quality = quality
        return bars

    # -- MarketDataProvider interface ------------------------------------------
    def fetch_ohlcv(self, *, exchange, start, end, isin="", symbol="",
                    interval="1d"):
        if not symbol:
            raise ProviderUnavailable(
                f"{SOURCE_LABEL}: symbol required (ISIN-only lookup "
                "unsupported); data UNAVAILABLE")
        ticker = ticker_for(symbol, exchange)
        payload = self._fetch_payload(ticker, start, end, interval)
        bars = self._parse(payload, exchange=exchange, symbol=symbol,
                           interval=interval)
        return [b for b in bars if start <= b.trading_date <= end]

    def fetch_many(self, symbols, *, exchange, start, end, interval="1d"):
        """Sequential throttled batch. Partial failure is recorded in
        self.warnings and the failed symbol is simply absent -- callers
        must check coverage; nothing is substituted for it."""
        out = {}
        for sym in symbols:
            try:
                out[str(sym).upper()] = self.fetch_ohlcv(
                    exchange=exchange, start=start, end=end, symbol=sym,
                    interval=interval)
            except ProviderUnavailable:
                continue  # warning already recorded by _record_failure
        return out

    def fetch_quotes(self, *, exchange, symbols):
        """Delayed quotes from the latest daily bar / payload meta.
        delay_seconds stays None: the delay is unknown, not faked."""
        end = self._now().date()
        start = end - _dt.timedelta(days=10)
        quotes = []
        for sym in symbols:
            ticker = ticker_for(sym, exchange)
            payload = self._fetch_payload(ticker, start, end, "1d")
            bars = self._parse(payload, exchange=exchange, symbol=sym,
                               interval="1d")
            if not bars:
                self._record_failure(ticker, "no usable bars for quote")
                continue
            meta = {}
            try:
                meta = payload["chart"]["result"][0].get("meta") or {}
            except Exception:
                meta = {}
            last = bars[-1]
            price = meta.get("regularMarketPrice") or last.close
            if meta.get("regularMarketTime"):
                observed = _dt.datetime.fromtimestamp(
                    meta["regularMarketTime"], IST)
            else:
                observed = _dt.datetime.combine(
                    last.trading_date, _dt.time(15, 30), IST)
            quotes.append(Quote(
                exchange=str(exchange).upper(),
                symbol=str(sym).strip().upper(), last_price=float(price),
                observed_at=observed, source=SOURCE_LABEL,
                retrieved_at=self._now(), status=DataStatus.SECONDARY,
                delay_seconds=None))
        return quotes

    def fetch_intraday(self, *, exchange, symbol, day, interval="5m"):
        return self.fetch_ohlcv(exchange=exchange, start=day, end=day,
                                symbol=symbol, interval=interval)

    def fetch_instruments(self, *, exchange):
        raise ProviderUnavailable(
            f"{SOURCE_LABEL}: instrument master UNAVAILABLE from this "
            "provider; use the exchange instrument master")

    def capabilities(self):
        detail = ("tier3 unofficial delayed Yahoo Finance data; "
                  "adjusted OHLC via adjclose ratio when present")
        return [
            ProviderCapability(self.name, "fetch_ohlcv", True, detail),
            ProviderCapability(self.name, "fetch_quotes", True,
                               "tier3 unofficial delayed; delay unknown"),
            ProviderCapability(self.name, "fetch_intraday", True, detail),
            ProviderCapability(self.name, "fetch_instruments", False,
                               "no instrument master from this provider"),
            ProviderCapability(self.name, "benchmark_nifty50", True,
                               BENCHMARK_LABEL),
        ]


# --- Quality / discrepancy / calendar checks -----------------------------------

def compare_with_stored(fetched_bars, stored_bars, *, discrepancy_pct=1.0):
    """Overlap close comparison vs stored (e.g. official BSE EOD) bars.
    Returns status OK | DISCREPANCY | UNAVAILABLE with per-date flags.
    Adjusted-vs-unadjusted caveat: see module docstring."""
    stored = {b.trading_date: b for b in stored_bars or []}
    flags, overlap = [], 0
    for b in fetched_bars or []:
        ref = stored.get(b.trading_date)
        if ref is None or not ref.close:
            continue
        overlap += 1
        diff_pct = abs(b.close / ref.close - 1) * 100
        if diff_pct > discrepancy_pct:
            flags.append({"date": b.trading_date.isoformat(),
                          "fetched_close": b.close,
                          "stored_close": ref.close,
                          "diff_pct": round(diff_pct, 3),
                          "stored_source": ref.source})
    if overlap == 0:
        return {"status": "UNAVAILABLE", "overlap": 0, "flagged": 0,
                "flags": [], "discrepancy_pct": discrepancy_pct,
                "detail": "no overlapping stored bars; comparison refused"}
    return {"status": "DISCREPANCY" if flags else "OK",
            "overlap": overlap, "flagged": len(flags), "flags": flags,
            "discrepancy_pct": discrepancy_pct}


def last_bar_calendar_check(bars, *, as_of,
                            calendar: MarketCalendar | None = None):
    """Last bar vs NSE calendar: OK | STALE | NON_TRADING_DAY_BAR |
    UNAVAILABLE. Expected last trading day is as_of itself when it is a
    trading day (callers checking pre-market should pass the previous
    session as as_of), else the prior trading day."""
    cal = calendar if calendar is not None else load_market_calendar()
    if not bars:
        return {"status": "UNAVAILABLE", "detail": "no bars supplied"}
    last = max(b.trading_date for b in bars)
    expected = as_of if cal.is_trading_day(as_of) else cal.prev_trading_day(as_of)
    if not cal.is_trading_day(last):
        status = "NON_TRADING_DAY_BAR"
    elif last < expected:
        status = "STALE"
    else:
        status = "OK"
    return {"status": status, "last_bar_date": last.isoformat(),
            "expected_last_trading_day": expected.isoformat(),
            "as_of": as_of.isoformat()}


# --- Benchmark helpers -----------------------------------------------------------

def benchmark_series(bars):
    """Close series indexed by trading date (for regime/RS params)."""
    import pandas as pd
    return pd.Series([b.close for b in bars],
                     index=[b.trading_date for b in bars], dtype=float)


def fetch_benchmark(provider, *, start, end):
    """^NSEI via the provider. Returns (bars, close_series, label).
    Raises ProviderUnavailable on failure -- no silent proxy."""
    bars = provider.fetch_ohlcv(exchange="NSE", start=start, end=end,
                                symbol=BENCHMARK_TICKER)
    if not bars:
        raise ProviderUnavailable(
            f"benchmark {BENCHMARK_LABEL} UNAVAILABLE: no usable bars")
    return bars, benchmark_series(bars), BENCHMARK_LABEL


def resolve_benchmark(provider, *, start, end, proxy_close=None,
                      proxy_label=None):
    """(series, label, warnings). Benchmark missing -> (None, None,
    [UNAVAILABLE warning]) unless the caller explicitly supplies a
    labelled proxy; an unlabelled proxy is refused."""
    try:
        _, series, label = fetch_benchmark(provider, start=start, end=end)
        return series, label, []
    except ProviderUnavailable as exc:
        warnings = [f"benchmark UNAVAILABLE: {exc}"]
    if proxy_close is not None:
        if not proxy_label:
            warnings.append("unlabelled proxy benchmark refused")
            return None, None, warnings
        warnings.append(f"using caller-supplied proxy benchmark: {proxy_label}")
        return proxy_close, proxy_label, warnings
    return None, None, warnings


def rs_vs_benchmark_pp(stock_bars, bench_series, *, period=63):
    """Date-aligned excess return (pp) over `period` common sessions.
    None when history is insufficient -- never a fabricated zero."""
    if bench_series is None or not stock_bars:
        return None
    bench = {d: float(v) for d, v in bench_series.items()}
    common = [(b.trading_date, b.close, bench[b.trading_date])
              for b in sorted(stock_bars, key=lambda x: x.trading_date)
              if b.trading_date in bench]
    if len(common) <= period:
        return None
    _, s_now, b_now = common[-1]
    _, s_then, b_then = common[-1 - period]
    if not s_then or not b_then:
        return None
    return round(((s_now / s_then) - (b_now / b_then)) * 100, 3)
