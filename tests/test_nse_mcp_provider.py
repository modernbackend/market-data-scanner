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
    def __init__(self, *, fail_status=None, malformed=False):
        self.calls = []
        self.fail_status = fail_status
        self.malformed = malformed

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
                value = SYNTH_HISTORY
            elif name == "cm_get_stock_quote":
                value = SYNTH_QUOTE
            elif name == "cm_get_equity_stocks":
                value = SYNTH_EQUITIES
            elif name == "cm_get_data_status":
                value = {
                    "indices": {
                        "gainers": {"lastCrawled": "2026-12-23T04:34:00Z"},
                        "loosers": {"lastCrawled": "2026-12-23T04:34:00Z"},
                    },
                    "crawlIntervalMinutes": 5,
                    "redisTtlMinutes": 15,
                }
            else:
                raise AssertionError("unexpected or forbidden MCP tool: " + name)
            if self.malformed:
                value = "not-json"
            return {"jsonrpc": "2.0", "id": json_body["id"], "result": {
                "content": [{"type": "text", "text": json.dumps(value)}],
                "isError": False,
            }}
        raise AssertionError("unexpected JSON-RPC method")


def make_provider(fake, *, now=lambda: NOW, sleep=lambda _: None, monotonic=lambda: 0.0):
    from stock_intel.nse_mcp_provider import NseMcpProvider
    return NseMcpProvider(
        transport=fake, now=now, sleep=sleep, monotonic=monotonic,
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
