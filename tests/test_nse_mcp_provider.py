"""P1.5 NSE MCP provider contract. Synthetic JSON-RPC fixtures only."""
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stock_intel.market_data import (
    DataStatus, MarketDataProvider, ProviderUnavailable,
)

BHAVCOPY_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
CMMKT_URL = "https://mcp.nseindia.in/cmmkt/mcp"
NOW = dt.datetime(2026, 12, 23, 10, 5, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
DAY = dt.date(2026, 12, 22)
SYNTH_HISTORY = {
    "symbol": "SYNTHCO",
    "date": "2026-12-22",
    "data": [{
        "date": "2026-12-22", "open": 100.0, "high": 105.0,
        "low": 99.0, "close": 104.0, "volume": 1234,
    }],
}
SYNTH_QUOTE = {
    "updatedAt": "2026-12-23T04:34:00Z",
    "stock": {
        "symbol": "SYNTHCO",
        "lastTradedPrice": 104.0,
        "latestTimestamp": "2026-12-23 10:00:00",
    },
}
SYNTH_EQUITIES = {"data": [{
    "symbol": "SYNTHCO", "name": "Synthetic Co",
    "isin": "INE000A01018", "exchange": "NSE",
}]}


class FakeMCPTransport:
    def __init__(self, *, fail_status=None, malformed=False,
                 quote_payload=None, status_payload=None, history_payload=None):
        self.calls = []
        self.fail_status = fail_status
        self.malformed = malformed
        self.quote_payload = quote_payload if quote_payload is not None else SYNTH_QUOTE
        self.status_payload = status_payload if status_payload is not None else {
            "indices": {
                "gainers": {"lastCrawled": "2026-12-23T04:34:00Z"},
                "loosers": {"lastCrawled": "2026-12-23T04:34:00Z"},
            },
            "crawlIntervalMinutes": 5,
            "redisTtlMinutes": 15,
        }
        self.history_payload = history_payload if history_payload is not None else SYNTH_HISTORY

    def __call__(self, method, url, *, headers, json_body=None, timeout=20):
        self.calls.append((method, url, dict(headers), json_body, timeout))
        if self.fail_status:
            raise ProviderUnavailable(f"HTTP {self.fail_status}")
        if json_body.get("method") == "initialize":
            return {"jsonrpc": "2.0", "id": json_body["id"], "result": {
                "protocolVersion": "2025-11-25",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "synthetic-nse", "version": "1.0.0"},
            }}
        if json_body.get("method") == "notifications/initialized":
            return None
        if json_body.get("method") == "tools/list":
            return {"jsonrpc": "2.0", "id": json_body["id"], "result": {
                "tools": [
                    {"name": "get_stock_history", "annotations": {"readOnlyHint": True}},
                    {"name": "get_corporate_actions", "annotations": {"readOnlyHint": True}},
                    {"name": "cm_get_stock_quote", "annotations": {"readOnlyHint": True}},
                    {"name": "cm_get_equity_stocks", "annotations": {"readOnlyHint": True}},
                    {"name": "cm_get_data_status", "annotations": {"readOnlyHint": True}},
                    {"name": "force_gc", "annotations": {"readOnlyHint": False}},
                ]
            }}
        if json_body.get("method") == "tools/call":
            params = json_body["params"]
            name = params["name"]
            if name == "get_stock_history":
                value = self.history_payload
            elif name == "cm_get_stock_quote":
                value = self.quote_payload
            elif name == "cm_get_equity_stocks":
                value = SYNTH_EQUITIES
            elif name == "cm_get_data_status":
                value = self.status_payload
            else:
                raise AssertionError("unexpected or forbidden MCP tool: " + name)
            if self.malformed:
                value = "not-json"
            return {"jsonrpc": "2.0", "id": json_body["id"], "result": {
                "content": [{"type": "text", "text": json.dumps(value)}],
                "isError": False,
            }}
        raise AssertionError("unexpected JSON-RPC method")


def make_provider(
    fake, *, now=lambda: NOW, sleep=lambda _: None, monotonic=lambda: 0.0,
    session_open=dt.time(9, 15), session_close=dt.time(15, 30),
    session_timezone="Asia/Kolkata", session_weekdays=frozenset(range(5)),
):
    from stock_intel.nse_mcp_provider import NseMcpProvider
    return NseMcpProvider(
        transport=fake, now=now, sleep=sleep, monotonic=monotonic,
        session_open=session_open, session_close=session_close,
        session_timezone=session_timezone, session_weekdays=session_weekdays,
    )


def test_01_provider_implements_existing_market_data_interface():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    assert isinstance(provider, MarketDataProvider)
    assert provider.name == "nse-mcp"
    assert provider.kind == "exchange"


def test_02_mcp_initialize_uses_discovered_protocol_version():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO")
    init = [call[3] for call in fake.calls if call[3] and call[3].get("method") == "initialize"]
    assert init
    assert init[0]["params"]["protocolVersion"] == "2025-11-25"


def test_03_history_uses_only_read_only_bhavcopy_tool_and_raw_prices():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    bars = provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO")
    assert len(bars) == 1
    bar = bars[0]
    assert (bar.open, bar.high, bar.low, bar.close, bar.volume) == (100, 105, 99, 104, 1234)
    assert bar.source == "nse mcp bhavcopy"
    assert bar.adjustment_status == "UNADJUSTED"
    assert bar.status == DataStatus.SECONDARY
    calls = [call[3]["params"] for call in fake.calls
             if call[3] and call[3].get("method") == "tools/call"]
    assert calls[0]["name"] == "get_stock_history"
    assert calls[0]["arguments"]["symbol"] == "SYNTHCO"


def test_04_quote_uses_cmmkt_and_source_timestamp():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    quotes = provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
    assert len(quotes) == 1
    quote = quotes[0]
    assert quote.last_price == 104.0
    assert quote.observed_at == dt.datetime(2026, 12, 23, 10, 0, tzinfo=NOW.tzinfo)
    assert quote.status == DataStatus.SECONDARY
    assert quote.source == "nse mcp cmmkt"
    assert quote.delay_seconds == 300.0
    assert any(call[1] == CMMKT_URL and call[3]
               and call[3].get("params", {}).get("name") == "cm_get_stock_quote"
               for call in fake.calls)


def test_16_nested_quote_parses_naive_timestamp_as_ist_and_uses_crawl_interval():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    quote = provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert quote.last_price == 104.0
    assert quote.observed_at == dt.datetime(
        2026, 12, 23, 10, 0, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30))
    )
    assert quote.delay_seconds == 300.0
    assert quote.status == DataStatus.SECONDARY


def test_05_instrument_discovery_uses_dynamic_equity_list():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    rows = provider.fetch_instruments(exchange="NSE")
    assert rows[0]["symbol"] == "SYNTHCO"
    assert rows[0]["isin"] == "INE000A01018"
    assert rows[0]["source"] == "nse mcp cmmkt"
    assert not any("SYNTHCO" in str(call[3]) for call in fake.calls
                   if call[3] and call[3].get("method") == "tools/call")


def test_06_intraday_is_explicitly_unavailable_not_fabricated():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    try:
        provider.fetch_intraday(exchange="NSE", symbol="SYNTHCO", day=DAY)
        raise AssertionError("NSE MCP must not pretend to provide intraday bars")
    except ProviderUnavailable as exc:
        assert "intraday" in str(exc).lower()
    assert fake.calls == []


def test_07_non_read_only_force_gc_tool_is_never_invoked():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    try:
        provider.call_tool(BHAVCOPY_URL, "force_gc", {})
        raise AssertionError("force_gc must be blocked")
    except ProviderUnavailable:
        pass
    assert not any(call[3] and call[3].get("params", {}).get("name") == "force_gc"
                   for call in fake.calls)


def test_08_http_403_stops_without_retry_or_fallback():
    fake = FakeMCPTransport(fail_status=403)
    provider = make_provider(fake)
    try:
        provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
        raise AssertionError("403 must stop")
    except ProviderUnavailable as exc:
        assert "403" in str(exc)
    assert len(fake.calls) == 1


def test_09_http_429_stops_without_retry_or_fallback():
    fake = FakeMCPTransport(fail_status=429)
    provider = make_provider(fake)
    try:
        provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO")
        raise AssertionError("429 must stop")
    except ProviderUnavailable as exc:
        assert "429" in str(exc)
    assert len(fake.calls) == 1


def test_10_malformed_tool_content_is_unavailable():
    fake = FakeMCPTransport(malformed=True)
    provider = make_provider(fake)
    try:
        provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
        raise AssertionError("malformed MCP result must fail closed")
    except ProviderUnavailable as exc:
        assert "malformed" in str(exc).lower()


def test_11_no_auth_or_broker_secret_headers_are_sent():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
    assert all("Authorization" not in call[2] for call in fake.calls)
    assert all("X-PrivateKey" not in call[2] for call in fake.calls)


def test_12_history_window_over_three_months_is_rejected_before_network():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    try:
        provider.fetch_ohlcv(
            exchange="NSE", start=dt.date(2026, 1, 1),
            end=dt.date(2026, 12, 22), symbol="SYNTHCO",
        )
        raise AssertionError("MCP history request limit must be respected")
    except ProviderUnavailable:
        pass
    assert fake.calls == []


def test_13_capabilities_do_not_claim_intraday_or_tick_live():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    caps = {item.capability: item for item in provider.capabilities()}
    assert caps["fetch_ohlcv"].supported is True
    assert caps["fetch_quotes"].supported is True
    assert caps["fetch_intraday"].supported is False
    assert caps["tick_live_quotes"].supported is False


def test_14_quotes_report_refresh_delay_and_not_tick_live():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    quote = provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert quote.delay_seconds == 300.0
    assert quote.status in (DataStatus.SECONDARY, DataStatus.STALE)


def test_15_all_tools_are_read_only_allowlisted_and_no_fallback_occurs():
    fake = FakeMCPTransport()
    provider = make_provider(fake)
    provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO")
    provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
    called = [call[3]["params"]["name"] for call in fake.calls
              if call[3] and call[3].get("method") == "tools/call"]
    assert set(called) <= {
        "get_stock_history", "cm_get_stock_quote", "cm_get_equity_stocks",
        "cm_get_data_status",
    }
    assert all("yfinance" not in call[1].lower() for call in fake.calls)





def _expect_provider_unavailable(action, message):
    try:
        action()
        raise AssertionError(message)
    except ProviderUnavailable:
        pass


def test_17_http_429_latches_provider_and_blocks_subsequent_requests():
    fake = FakeMCPTransport(fail_status=429)
    provider = make_provider(fake)
    _expect_provider_unavailable(
        lambda: provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO"),
        "first 429 must fail",
    )
    first_count = len(fake.calls)
    _expect_provider_unavailable(
        lambda: provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"]),
        "latched provider must fail without another request",
    )
    assert len(fake.calls) == first_count


def test_18_untrusted_large_crawl_interval_is_capped_and_old_quote_is_stale():
    old = dict(SYNTH_QUOTE)
    old["stock"] = dict(SYNTH_QUOTE["stock"], latestTimestamp="2026-12-22 10:00:00")
    fake = FakeMCPTransport(
        quote_payload=old,
        status_payload={"crawlIntervalMinutes": 100000},
    )
    quote = make_provider(fake).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert quote.status == DataStatus.STALE


def test_19_missing_crawl_interval_marks_quote_stale_not_fresh():
    fake = FakeMCPTransport(
        quote_payload=SYNTH_QUOTE,
        status_payload={"indices": {}},
    )
    quote = make_provider(fake).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert quote.status == DataStatus.STALE


def test_20_far_future_quote_timestamp_is_rejected():
    future = dict(SYNTH_QUOTE)
    future["stock"] = dict(SYNTH_QUOTE["stock"], latestTimestamp="2026-12-24 10:05:00")
    fake = FakeMCPTransport(quote_payload=future)
    _expect_provider_unavailable(
        lambda: make_provider(fake).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"]),
        "far-future timestamp must fail closed",
    )


def test_21_quote_symbol_mismatch_is_rejected():
    other = dict(SYNTH_QUOTE)
    other["stock"] = dict(SYNTH_QUOTE["stock"], symbol="OTHER")
    fake = FakeMCPTransport(quote_payload=other)
    _expect_provider_unavailable(
        lambda: make_provider(fake).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"]),
        "mismatched quote symbol must fail closed",
    )


def test_22_history_symbol_mismatch_is_rejected():
    wrong = {
        "symbol": "OTHER",
        "data": [{
            "symbol": "OTHER", "date": "2026-12-22",
            "open": 100, "high": 105, "low": 99, "close": 104, "volume": 1234,
        }],
    }
    fake = FakeMCPTransport(history_payload=wrong)
    _expect_provider_unavailable(
        lambda: make_provider(fake).fetch_ohlcv(
            exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO"
        ),
        "mismatched history symbol must fail closed",
    )


def test_23_history_pagination_is_followed_until_requested_start_is_covered():
    older_payload = {
        "symbol": "SYNTHCO", "from_date": "2026-12-01",
        "to_date": "2026-12-22", "trading_days": 2,
        "next_end_date": None,
        "data": [
            {"symbol": "SYNTHCO", "date": "2026-12-01", "open": 90,
             "high": 95, "low": 89, "close": 94, "volume": 500},
            {"symbol": "SYNTHCO", "date": "2026-12-22", "open": 100,
             "high": 105, "low": 99, "close": 104, "volume": 1234},
        ],
    }
    initial_payload = {
        "symbol": "SYNTHCO", "from_date": "2026-12-15",
        "to_date": "2026-12-22", "trading_days": 1,
        "next_end_date": "2026-12-14",
        "data": [SYNTH_HISTORY["data"][0]],
    }
    fake = FakeMCPTransport(history_payload=initial_payload)
    fake.history_pages = [initial_payload, older_payload]
    original_call = fake.__call__
    def paged_call(method, url, *, headers, json_body=None, timeout=20):
        if json_body and json_body.get("method") == "tools/call":
            params = json_body["params"]
            if params["name"] == "get_stock_history":
                page = fake.history_pages.pop(0)
                return {
                    "jsonrpc": "2.0", "id": json_body["id"], "result": {
                        "content": [{"type": "text", "text": json.dumps(page)}],
                        "isError": False,
                    },
                }
        return original_call(method, url, headers=headers, json_body=json_body, timeout=timeout)
    fake.__call__ = paged_call
    fake2 = FakeMCPTransport(history_payload=initial_payload)
    fake2.history_pages = [initial_payload, older_payload]
    def transport(method, url, *, headers, json_body=None, timeout=20):
        if json_body and json_body.get("method") == "tools/call" and json_body["params"]["name"] == "get_stock_history":
            page = fake2.history_pages.pop(0)
            fake2.calls.append((method, url, dict(headers), json_body, timeout))
            return {"jsonrpc":"2.0","id":json_body["id"],"result":{
                "content":[{"type":"text","text":json.dumps(page)}],"isError":False}}
        return FakeMCPTransport.__call__(fake2,method,url,headers=headers,json_body=json_body,timeout=timeout)
    provider = make_provider(transport)
    bars = provider.fetch_ohlcv(
        exchange="NSE", start=dt.date(2026, 12, 1),
        end=dt.date(2026, 12, 22), symbol="SYNTHCO",
    )
    assert [bar.trading_date for bar in bars] == [
        dt.date(2026, 12, 1), dt.date(2026, 12, 22)
    ]


def test_24_market_closed_flag_is_false_during_configured_session():
    fake = FakeMCPTransport()
    quote = make_provider(fake).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert quote.market_closed is False


def test_25_market_closed_flag_is_true_outside_session_boundaries():
    # Keep the synthetic source timestamp at or before the injected 09:14 IST
    # retrieval clock so the future-timestamp guard does not mask session logic.
    quote_payload = dict(SYNTH_QUOTE)
    quote_payload["stock"] = dict(
        SYNTH_QUOTE["stock"], latestTimestamp="2026-12-23 09:14:00"
    )
    quote_payload["updatedAt"] = "2026-12-23T09:14:00+05:30"
    fake = FakeMCPTransport(quote_payload=quote_payload)
    before = make_provider(
        fake, now=lambda: dt.datetime(2026, 12, 23, 9, 14, tzinfo=NOW.tzinfo)
    ).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    after = make_provider(
        fake, now=lambda: dt.datetime(2026, 12, 23, 15, 30, tzinfo=NOW.tzinfo)
    ).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert before.market_closed is True
    assert after.market_closed is True


def test_26_market_closed_flag_is_true_on_configured_non_trading_weekday():
    fake = FakeMCPTransport()
    saturday = dt.datetime(2026, 12, 26, 10, 5, tzinfo=NOW.tzinfo)
    quote = make_provider(fake, now=lambda: saturday).fetch_quotes(
        exchange="NSE", symbols=["SYNTHCO"]
    )[0]
    assert quote.market_closed is True


def test_27_market_session_is_runtime_configurable():
    fake = FakeMCPTransport()
    provider = make_provider(
        fake,
        session_open=dt.time(10, 0),
        session_close=dt.time(11, 0),
        session_timezone="Asia/Kolkata",
    )
    during = provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert during.market_closed is False

    after = make_provider(
        FakeMCPTransport(),
        now=lambda: dt.datetime(2026, 12, 23, 11, 1, tzinfo=NOW.tzinfo),
        session_open="10:00",
        session_close="11:00",
        session_timezone="Asia/Kolkata",
    ).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])[0]
    assert after.market_closed is True


def test_28_initialize_and_tools_call_advertise_json_and_event_stream():
    fake = FakeMCPTransport()
    make_provider(fake).fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
    relevant = [
        call for call in fake.calls
        if call[3] and call[3].get("method") in ("initialize", "tools/call")
    ]
    assert relevant
    assert all(call[2].get("Accept") == "application/json, text/event-stream"
               for call in relevant)


if __name__ == "__main__":
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith("test_") and callable(fn)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"{len(tests) - failed}/{len(tests)} PASS")
    raise SystemExit(1 if failed else 0)
