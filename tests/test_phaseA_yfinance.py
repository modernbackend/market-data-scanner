"""Phase A: yfinance/Yahoo-chart provider, cache, quality, calendar,
benchmark/RS wiring. OFFLINE only: synthetic payloads via mock transport,
no network, no real equity symbols (synthetic fixtures + index identifier).
"""
import datetime as dt
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

import pandas as pd

from stock_intel.config import load_profile
from stock_intel.india import (IST, is_trading_day, load_holiday_file,
                               load_market_calendar)
from stock_intel.market_data import DataStatus, OHLCVBar, ProviderUnavailable
from stock_intel.yfinance_provider import (
    BENCHMARK_LABEL, BENCHMARK_TICKER, TransportError, YFinanceProvider,
    compare_with_stored, fetch_benchmark, last_bar_calendar_check,
    resolve_benchmark, ticker_for)

START = dt.date(2026, 12, 14)
END = dt.date(2026, 12, 21)


def payload(rows, meta_extra=None):
    """Yahoo chart-API shaped synthetic payload. rows: list of
    (date, open, high, low, close, volume, adjclose|None)."""
    ts = [int(dt.datetime.combine(r[0], dt.time(9, 15), IST).timestamp())
          for r in rows]
    quote = {"open": [r[1] for r in rows], "high": [r[2] for r in rows],
             "low": [r[3] for r in rows], "close": [r[4] for r in rows],
             "volume": [r[5] for r in rows]}
    indicators = {"quote": [quote]}
    if any(r[6] is not None for r in rows):
        indicators["adjclose"] = [{"adjclose": [r[6] for r in rows]}]
    meta = {"currency": "INR", "exchangeTimezoneName": "Asia/Kolkata",
            "regularMarketPrice": rows[-1][4] if rows else None,
            "regularMarketTime": ts[-1] if ts else None}
    meta.update(meta_extra or {})
    return {"chart": {"result": [{"meta": meta, "timestamp": ts,
                                  "indicators": indicators}],
                      "error": None}}


def good_rows(n=5, base=100.0, adj_ratio=0.9):
    days = [START + dt.timedelta(days=i) for i in range(n)]
    return [(d, base + i, base + i + 2, base + i - 1, base + i + 1,
             100000 + i, (base + i + 1) * adj_ratio) for i, d in enumerate(days)]


class FakeTransport:
    def __init__(self, rows=None, fail_times=0, error=None):
        self.rows = rows if rows is not None else good_rows()
        self.fail_times = fail_times
        self.error = error or TransportError("synthetic transport failure")
        self.calls = []

    def __call__(self, ticker, start, end, interval):
        self.calls.append((ticker, start, end, interval))
        if self.fail_times > 0:
            self.fail_times -= 1
            raise self.error
        return payload(self.rows)


def provider(tmp, transport, **kw):
    kw.setdefault("sleep", lambda s: None)
    kw.setdefault("min_interval_seconds", 0)
    return YFinanceProvider(cache_path=pathlib.Path(tmp) / "cache.db",
                            transport=transport, **kw)


# --- mapping / labels -------------------------------------------------------

def test_01_ticker_mapping_dynamic():
    assert ticker_for("TESTCO", "NSE") == "TESTCO.NS"
    assert ticker_for("TESTCO", "BSE") == "TESTCO.BO"
    assert ticker_for("testco", "NSE") == "TESTCO.NS"
    assert ticker_for("TESTCO.NS", "NSE") == "TESTCO.NS"
    assert ticker_for(BENCHMARK_TICKER, "NSE") == "^NSEI"  # index identifier
    try:
        ticker_for("TESTCO", "NYSE")
        raise AssertionError("unknown exchange must raise")
    except ValueError:
        pass


def test_02_provider_identity_and_capabilities():
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, FakeTransport())
        assert p.name == "yfinance"
        assert "tier3" in p.kind or "unofficial" in p.kind
        caps = {c.capability: c for c in p.capabilities()}
        assert caps["fetch_ohlcv"].supported is True
        assert "unofficial" in caps["fetch_ohlcv"].detail
        assert "delayed" in caps["fetch_ohlcv"].detail
        assert caps["fetch_instruments"].supported is False
        try:
            p.fetch_instruments(exchange="NSE")
            raise AssertionError("instruments must raise ProviderUnavailable")
        except ProviderUnavailable:
            pass


# --- adjusted math / quality -------------------------------------------------

def test_03_adjusted_ohlc_math_and_labels():
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, FakeTransport())
        bars = p.fetch_ohlcv(exchange="NSE", start=START, end=END,
                             symbol="TESTCO")
        assert len(bars) == 5
        b = bars[0]  # raw o/h/l/c 100/102/99/101, adjclose 90.9, ratio 0.9
        assert abs(b.open - 90.0) < 1e-9
        assert abs(b.high - 91.8) < 1e-9
        assert abs(b.low - 89.1) < 1e-9
        assert abs(b.close - 90.9) < 1e-9
        assert abs(b.adjusted_close - 90.9) < 1e-9
        assert b.adjustment_status == "ADJUSTED"
        assert b.symbol == "TESTCO" and b.exchange == "NSE"
        assert "tier3" in b.source and "unofficial" in b.source
        assert "delayed" in b.source
        assert b.status == DataStatus.SECONDARY


def test_04_missing_adjclose_is_unknown_not_invented():
    rows = [(r[0], r[1], r[2], r[3], r[4], r[5], None) for r in good_rows()]
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, FakeTransport(rows))
        bars = p.fetch_ohlcv(exchange="NSE", start=START, end=END,
                             symbol="TESTCO")
        assert bars[0].adjustment_status == "UNKNOWN"
        assert bars[0].adjusted_close is None
        assert bars[0].close == 101.0  # raw close kept, nothing invented


def test_05_quality_drops_zero_volume_and_bad_prices_with_counts():
    rows = good_rows(3) + [
        (START + dt.timedelta(days=3), 103, 105, 102, 104, 0, 93.6),      # zero vol
        (START + dt.timedelta(days=4), -1, 105, 102, 104, 1000, 93.6),    # negative
        (START + dt.timedelta(days=5), 103, 105, 102, None, 1000, None),  # missing
    ]
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, FakeTransport(rows))
        bars = p.fetch_ohlcv(exchange="NSE", start=START, end=END,
                             symbol="TESTCO")
        assert len(bars) == 3
        q = p.last_quality
        assert q["rows_seen"] == 6 and q["rows_kept"] == 3
        assert q["dropped_zero_volume"] == 1
        assert q["dropped_bad_price"] == 2


# --- cache / throttle / retry / failure --------------------------------------

def test_06_cache_hit_no_second_transport_call():
    with tempfile.TemporaryDirectory() as tmp:
        t = FakeTransport()
        p = provider(tmp, t)
        a = p.fetch_ohlcv(exchange="NSE", start=START, end=END, symbol="TESTCO")
        b = p.fetch_ohlcv(exchange="NSE", start=START, end=END, symbol="TESTCO")
        assert len(t.calls) == 1, t.calls
        assert [x.close for x in a] == [x.close for x in b]
        # a fresh provider instance over the same cache file also hits cache
        p2 = provider(tmp, t)
        p2.fetch_ohlcv(exchange="NSE", start=START, end=END, symbol="TESTCO")
        assert len(t.calls) == 1


def test_07_throttle_and_retry_backoff_injected():
    sleeps = []
    clock = [1000.0]
    with tempfile.TemporaryDirectory() as tmp:
        t = FakeTransport(fail_times=2)
        p = YFinanceProvider(
            cache_path=pathlib.Path(tmp) / "c.db", transport=t,
            min_interval_seconds=2.0, max_retries=3, backoff_base_seconds=0.5,
            sleep=lambda s: (sleeps.append(s), clock.__setitem__(0, clock[0] + s)),
            clock=lambda: clock[0])
        bars = p.fetch_ohlcv(exchange="NSE", start=START, end=END,
                             symbol="TESTCO")
        assert len(bars) == 5 and len(t.calls) == 3
        # exponential backoff sleeps present (0.5 then 1.0), throttle honoured
        assert 0.5 in sleeps and 1.0 in sleeps, sleeps


def test_08_failure_raises_warning_no_silent_fallback():
    with tempfile.TemporaryDirectory() as tmp:
        t = FakeTransport(fail_times=99)
        p = provider(tmp, t, max_retries=1)
        try:
            p.fetch_ohlcv(exchange="NSE", start=START, end=END, symbol="TESTCO")
            raise AssertionError("must raise ProviderUnavailable")
        except ProviderUnavailable as e:
            assert "TESTCO" in str(e) or "TESTCO.NS" in str(e)
        assert p.warnings, "failure warning must be recorded"
        assert any("UNAVAILABLE" in w for w in p.warnings)


def test_09_rate_limit_429_no_retry():
    with tempfile.TemporaryDirectory() as tmp:
        t = FakeTransport(fail_times=99,
                          error=TransportError("rate limited", status_code=429))
        p = provider(tmp, t, max_retries=5)
        try:
            p.fetch_ohlcv(exchange="NSE", start=START, end=END, symbol="TESTCO")
            raise AssertionError("must raise")
        except ProviderUnavailable:
            pass
        assert len(t.calls) == 1, "429 is a hard stop, never retried"


def test_10_fetch_many_partial_failure_recorded_not_hidden():
    class Flaky(FakeTransport):
        def __call__(self, ticker, start, end, interval):
            if ticker.startswith("SYNTHCO"):
                self.calls.append((ticker, start, end, interval))
                raise TransportError("synthetic down")
            return super().__call__(ticker, start, end, interval)
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, Flaky(), max_retries=0)
        out = p.fetch_many(["TESTCO", "SYNTHCO"], exchange="NSE",
                           start=START, end=END)
        assert set(out) == {"TESTCO"} and len(out["TESTCO"]) == 5
        assert any("SYNTHCO" in w for w in p.warnings)


def test_11_quotes_and_intraday_labelled_delayed():
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, FakeTransport())
        quotes = p.fetch_quotes(exchange="NSE", symbols=["TESTCO"])
        assert len(quotes) == 1
        q = quotes[0]
        assert q.symbol == "TESTCO" and q.last_price > 0
        assert "unofficial" in q.source and "delayed" in q.source
        assert q.delay_seconds is None  # unknown delay stated, not faked
        bars = p.fetch_intraday(exchange="NSE", symbol="TESTCO",
                                day=START, interval="5m")
        assert bars and bars[0].interval == "5m"


# --- calendar -----------------------------------------------------------------

def test_12_calendar_holidays_session_and_file():
    cal = load_market_calendar()
    assert is_trading_day(dt.date(2026, 12, 25), cal) is False  # Christmas
    assert is_trading_day(dt.date(2026, 12, 21), cal) is True   # Monday
    assert is_trading_day(dt.date(2026, 12, 26), cal) is False  # Saturday
    assert cal.is_market_open(dt.datetime(2026, 12, 21, 10, 0, tzinfo=IST))
    assert not cal.is_market_open(dt.datetime(2026, 12, 21, 9, 0, tzinfo=IST))
    assert not cal.is_market_open(dt.datetime(2026, 12, 21, 15, 30, tzinfo=IST))
    meta = load_holiday_file()
    assert meta["holidays"], "sourced holiday entries expected"
    assert meta.get("source"), "source attribution required"
    assert any(h["date"] == "2026-12-25" for h in meta["holidays"])


def test_13_last_bar_calendar_check():
    def bar(day):
        return OHLCVBar(exchange="NSE", trading_date=day, open=1, high=1,
                        low=1, close=1, volume=1, source="synthetic",
                        retrieved_at=dt.datetime(2026, 12, 22, tzinfo=IST),
                        symbol="TESTCO")
    # as_of Tue 22 Dec 2026, last bar Fri 18 Dec -> stale vs calendar
    chk = last_bar_calendar_check([bar(dt.date(2026, 12, 18))],
                                  as_of=dt.date(2026, 12, 22))
    assert chk["status"] == "STALE" and chk["expected_last_trading_day"] == "2026-12-22"
    chk = last_bar_calendar_check([bar(dt.date(2026, 12, 22))],
                                  as_of=dt.date(2026, 12, 22))
    assert chk["status"] == "OK"
    # a bar dated on Christmas (holiday) is itself a quality flag
    chk = last_bar_calendar_check([bar(dt.date(2026, 12, 25))],
                                  as_of=dt.date(2026, 12, 28))
    assert chk["status"] == "NON_TRADING_DAY_BAR"


# --- discrepancy vs stored EOD -------------------------------------------------

def test_14_discrepancy_flag_vs_stored_bars():
    def bar(day, close, source):
        return OHLCVBar(exchange="BSE", trading_date=day, open=close,
                        high=close, low=close, close=close, volume=1000,
                        source=source,
                        retrieved_at=dt.datetime(2026, 12, 22, tzinfo=IST),
                        symbol="TESTCO")
    fetched = [bar(START, 100.0, "yfinance tier3 unofficial delayed"),
               bar(START + dt.timedelta(days=1), 110.0, "yfinance tier3")]
    stored = [bar(START, 100.5, "BSE EOD"),                    # 0.5% diff: ok
              bar(START + dt.timedelta(days=1), 100.0, "BSE EOD")]  # 10%: flag
    out = compare_with_stored(fetched, stored, discrepancy_pct=1.0)
    assert out["overlap"] == 2 and out["flagged"] == 1
    assert out["status"] == "DISCREPANCY"
    assert out["flags"][0]["date"] == (START + dt.timedelta(days=1)).isoformat()
    ok = compare_with_stored(fetched[:1], stored[:1], discrepancy_pct=1.0)
    assert ok["status"] == "OK" and ok["flagged"] == 0
    none = compare_with_stored(fetched, [], discrepancy_pct=1.0)
    assert none["status"] == "UNAVAILABLE" and none["overlap"] == 0


# --- benchmark + RS wiring ------------------------------------------------------

def bench_rows(n=90, base=20000.0, step=20.0):
    days, d = [], dt.date(2026, 8, 3)
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d += dt.timedelta(days=1)
    return [(day, base + step * i, base + step * i + 50,
             base + step * i - 50, base + step * i + 10, 1000000,
             base + step * i + 10) for i, day in enumerate(days)]


def test_15_benchmark_fetch_label_and_series():
    with tempfile.TemporaryDirectory() as tmp:
        t = FakeTransport(bench_rows())
        p = provider(tmp, t)
        bars, series, label = fetch_benchmark(
            p, start=dt.date(2026, 8, 3), end=dt.date(2026, 12, 31))
        assert t.calls[0][0] == "^NSEI"
        assert label == BENCHMARK_LABEL
        assert "NIFTY 50" in label and "unofficial delayed" in label
        assert len(bars) == 90 and len(series) == 90
        assert series.iloc[-1] > series.iloc[0]


def test_16_benchmark_missing_unavailable_proxy_only_if_labelled():
    with tempfile.TemporaryDirectory() as tmp:
        p = provider(tmp, FakeTransport(fail_times=99), max_retries=0)
        series, label, warnings = resolve_benchmark(
            p, start=START, end=END)
        assert series is None and label is None
        assert any("UNAVAILABLE" in w for w in warnings)
        # unlabelled proxy refused
        proxy = pd.Series([1.0, 2.0])
        series, label, warnings = resolve_benchmark(
            p, start=START, end=END, proxy_close=proxy, proxy_label="")
        assert series is None
        # explicitly labelled proxy accepted, label preserved verbatim
        series, label, warnings = resolve_benchmark(
            p, start=START, end=END, proxy_close=proxy,
            proxy_label="PROXY synthetic equal-weight (caller supplied)")
        assert series is not None and "PROXY" in label


def test_17_regime_and_rs_accept_benchmark_label():
    from stock_intel.analytics.regime import classify_regime
    from stock_intel.analytics.relative_strength import compute_relative_strength
    rows = bench_rows()
    bench = pd.Series([r[4] for r in rows],
                      index=[r[0] for r in rows])
    as_of = rows[-1][0]
    regime = classify_regime(as_of=as_of, benchmark_close=bench,
                             benchmark_label=BENCHMARK_LABEL)
    assert regime.benchmark_label == BENCHMARK_LABEL
    assert regime.regime != "UNAVAILABLE"
    bars = pd.DataFrame([{"trading_date": r[0], "isin": "INE000TEST01",
                          "symbol": "TESTCO", "close": 100 + i * 0.5,
                          "volume": 500000, "turnover": 50000000}
                         for i, r in enumerate(rows)])
    rs = compute_relative_strength(as_of=as_of, bars=bars,
                                   benchmark_close=bench,
                                   benchmark_label=BENCHMARK_LABEL)
    assert rs["benchmark_label"] == BENCHMARK_LABEL
    assert rs["status"] == "OK"


def test_18_cli_snapshot_rs_wiring_and_ranking_coverage():
    from stock_intel import cli, ranking
    rows = bench_rows()
    bench = pd.Series([r[4] for r in rows], index=[r[0] for r in rows])
    stock_bars = [OHLCVBar(
        exchange="NSE", trading_date=r[0], open=100 + i * 0.5,
        high=101 + i * 0.5, low=99 + i * 0.5, close=100 + i * 0.5,
        volume=500000, source="yfinance tier3 unofficial delayed",
        retrieved_at=dt.datetime(2026, 12, 22, tzinfo=IST), symbol="TESTCO",
        adjustment_status="ADJUSTED") for i, r in enumerate(rows)]
    snaps = cli.build_snapshots(bars_by_symbol={"TESTCO": stock_bars},
                                benchmark_close=bench,
                                benchmark_label=BENCHMARK_LABEL)
    snap = snaps["TESTCO"]
    assert snap["rs_vs_bench_pp"] is not None
    assert snap["rs_vs_bench_pp"] > 0  # stock ramp beats benchmark ramp
    assert snap["benchmark_label"] == BENCHMARK_LABEL
    # ranking: RS component now covered -> coverage includes its 10 weight
    agg = pd.DataFrame([{"symbol": "TESTCO", "scanner_count": 3,
                         "weighted_scanner_count": 3.0, "category_breadth": 2,
                         "tradable": True}])
    profile = load_profile()
    with_rs = ranking.rank(agg, profile, snaps)
    without = ranking.rank(agg, profile, {"TESTCO": {**snap,
                                                     "rs_vs_bench_pp": None}})
    assert with_rs.iloc[0]["score_relative_strength"] is not None
    assert (with_rs.iloc[0]["score_coverage_pct"]
            == without.iloc[0]["score_coverage_pct"] + 10)


def test_19_config_opt_in_defaults():
    profile = load_profile()
    yf = profile["yfinance"]
    assert yf["enabled"] is False  # opt-in: no live fetch by default
    assert yf["cache_path"] and yf["min_interval_seconds"] >= 0
    assert profile["data_quality"]["yfinance_discrepancy_pct"] == 1.0

if __name__ == "__main__":
    for _name, _fn in sorted(globals().items()):
        if _name.startswith("test_"):
            _fn(); print(f"PASS {_name}")
