"""P1 Angel One SmartAPI provider contract. Offline synthetic fixtures only."""
import datetime as dt
import pathlib
import sys
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from stock_intel.market_data import (BrokerDataProvider, DataStatus,
                                     ProviderUnavailable)

NOW = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
DAY = dt.date(2026, 12, 22)
ENV = {
    "ANGELONE_API_KEY": "unit-test-api-key",
    "ANGELONE_CLIENT_CODE": "SYNTHETIC-CLIENT",
    "ANGELONE_MPIN": "1234",
    "ANGELONE_TOTP_SECRET": "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ",
    "ANGELONE_CLIENT_LOCAL_IP": "192.0.2.10",
    "ANGELONE_CLIENT_PUBLIC_IP": "198.51.100.10",
    "ANGELONE_MAC_ADDRESS": "02:00:00:00:00:01",
}
MASTER = [
    {"token": "12345", "symbol": "SYNTHCO-EQ", "name": "SYNTHCO",
     "exch_seg": "nse_cm", "instrumenttype": "", "isin": "INE000A01018"},
    {"token": "67890", "symbol": "SYNTHCO-B", "name": "SYNTHCO",
     "exch_seg": "bse_cm", "instrumenttype": "", "isin": "INE000A01018"},
]


class FakeTransport:
    """Captures requests and returns only synthetic SmartAPI-shaped data."""

    def __init__(self, *, candle_rows=None, quote_rows=None, failure=None,
                 failure_endpoint="getCandleData"):
        self.calls = []
        self.candle_rows = candle_rows if candle_rows is not None else [
            ["2026-12-22T09:15:00+05:30", 100.0, 105.0, 99.0, 104.0, 1234]
        ]
        self.quote_rows = quote_rows if quote_rows is not None else [{
            "exchange": "NSE", "tradingSymbol": "SYNTHCO-EQ",
            "symbolToken": "12345", "ltp": 104.0,
            "exchFeedTime": "22-Dec-2026 15:30:00",
        }]
        self.failure = failure
        self.failure_endpoint = failure_endpoint

    def __call__(self, method, url, *, headers, json_body=None, timeout=20):
        self.calls.append((method, url, dict(headers), json_body, timeout))
        if url.endswith("loginByPassword"):
            return {"status": True, "message": "SUCCESS", "errorcode": "",
                    "data": {"jwtToken": "unit-test-jwt",
                             "refreshToken": "synthetic-refresh",
                             "feedToken": "synthetic-feed"}}
        if url.endswith("OpenAPIScripMaster.json"):
            return MASTER
        if self.failure and self.failure_endpoint and url.endswith(self.failure_endpoint):
            return self.failure
        if url.endswith("getCandleData"):
            return {"status": True, "message": "SUCCESS",
                    "errorcode": "", "data": self.candle_rows}
        if url.endswith("/quote/"):
            return {"status": True, "message": "SUCCESS", "errorcode": "",
                    "data": {"fetched": self.quote_rows, "unfetched": []}}
        raise AssertionError("unexpected endpoint: " + url)


def make_provider(transport, *, env=ENV):
    from stock_intel.angel_provider import AngelProvider
    with patch.dict("os.environ", env, clear=True):
        provider = AngelProvider(transport=transport, now=lambda: NOW)
        provider.authenticate("synthetic-test-vault-ref")
        return provider


def test_01_angel_provider_implements_existing_broker_interface():
    from stock_intel.angel_provider import AngelProvider
    with patch.dict("os.environ", ENV, clear=True):
        provider = AngelProvider(transport=FakeTransport(), now=lambda: NOW)
    assert isinstance(provider, BrokerDataProvider)
    assert provider.name == "angelone"
    assert provider.kind == "broker"


def test_02_missing_env_configuration_fails_closed_without_network():
    from stock_intel.angel_provider import AngelProvider
    fake = FakeTransport()
    with patch.dict("os.environ", {}, clear=True):
        try:
            AngelProvider(transport=fake, now=lambda: NOW)
            raise AssertionError("missing SmartAPI environment must fail closed")
        except ProviderUnavailable as exc:
            assert "ANGELONE_API_KEY" in str(exc)
            assert "ANGELONE_CLIENT_CODE" in str(exc)
    assert fake.calls == []


def test_03_instrument_master_maps_symbols_to_exchange_tokens():
    fake = FakeTransport()
    provider = make_provider(fake)
    nse = provider.fetch_instruments(exchange="NSE")
    bse = provider.fetch_instruments(exchange="BSE")
    assert nse[0]["symbol"] == "SYNTHCO"
    assert nse[0]["security_code"] == "12345"
    assert nse[0]["isin"] == "INE000A01018"
    assert bse[0]["security_code"] == "67890"
    assert all(row["source"] == "angelone smartapi" for row in nse + bse)
    assert len([call for call in fake.calls
                if call[0] == "GET" and call[1].endswith("OpenAPIScripMaster.json")]) == 1
    master_call = next(call for call in fake.calls if call[1].endswith("OpenAPIScripMaster.json"))
    assert "Authorization" not in master_call[2]
    assert "X-PrivateKey" not in master_call[2]


def test_04_historical_bars_are_source_labelled_and_adjustment_unknown():
    fake = FakeTransport()
    provider = make_provider(fake)
    bars = provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY,
                                symbol="SYNTHCO", interval="1d")
    assert len(bars) == 1
    bar = bars[0]
    assert (bar.open, bar.high, bar.low, bar.close, bar.volume) == (
        100.0, 105.0, 99.0, 104.0, 1234.0)
    assert bar.trading_date == DAY and bar.exchange == "NSE"
    assert bar.security_code == "12345"
    assert bar.source == "angelone smartapi"
    assert bar.status == DataStatus.SECONDARY
    assert bar.adjustment_status == "UNKNOWN"
    request = next(call for call in fake.calls if call[1].endswith("getCandleData"))
    assert request[3]["symboltoken"] == "12345"
    assert request[3]["interval"] == "ONE_DAY"
    assert request[3]["exchange"] == "NSE"


def test_05_quote_uses_exchange_timestamp_and_read_only_quote_endpoint():
    fake = FakeTransport()
    provider = make_provider(fake)
    quotes = provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
    assert len(quotes) == 1
    quote = quotes[0]
    assert quote.last_price == 104.0
    assert quote.observed_at == dt.datetime(2026, 12, 22, 15, 30, tzinfo=NOW.tzinfo)
    assert quote.source == "angelone smartapi"
    call = next(call for call in fake.calls if call[1].endswith("/quote/"))
    assert call[3]["mode"] == "FULL"
    assert call[3]["exchangeTokens"] == {"NSE": ["12345"]}
    assert "order" not in call[1].lower()


def test_06_intraday_uses_historical_market_data_endpoint():
    fake = FakeTransport(candle_rows=[
        ["2026-12-22T09:15:00+05:30", 100.0, 101.0, 99.0, 100.5, 200]
    ])
    provider = make_provider(fake)
    bars = provider.fetch_intraday(exchange="NSE", symbol="SYNTHCO",
                                   day=DAY, interval="5m")
    assert len(bars) == 1 and bars[0].interval == "5m"
    call = next(call for call in fake.calls if call[1].endswith("getCandleData"))
    assert call[3]["interval"] == "FIVE_MINUTE"


def test_07_api_failure_is_unavailable_and_never_silently_falls_back():
    fake = FakeTransport(failure={"status": False, "message": "synthetic denied",
                                  "errorcode": "AB1004", "data": None})
    provider = make_provider(fake)
    try:
        provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY,
                             symbol="SYNTHCO")
        raise AssertionError("failed SmartAPI response must not return data")
    except ProviderUnavailable as exc:
        assert "UNAVAILABLE" in str(exc)
        assert "unit-test-api-key" not in str(exc)
        assert "unit-test-jwt" not in str(exc)
    assert len(fake.calls) == 3  # synthetic login + instrument master + history


def test_08_secrets_are_not_in_repr_and_only_market_data_routes_are_used():
    fake = FakeTransport()
    provider = make_provider(fake)
    assert "unit-test-api-key" not in repr(provider)
    assert "unit-test-jwt" not in repr(provider)
    provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY, symbol="SYNTHCO")
    paths = [call[1].lower() for call in fake.calls]
    assert all(any(token in path for token in
                   ("loginbypassword", "openapiscripmaster", "getcandledata")) for path in paths)
    assert not any(any(word in path for word in
                       ("/order", "/portfolio", "/holding", "/position"))
                   for path in paths)
    assert sum("loginbypassword" in path for path in paths) == 1


def test_09_quote_batch_limit_is_enforced_before_transport():
    fake = FakeTransport()
    provider = make_provider(fake)
    try:
        provider.fetch_quotes(exchange="NSE", symbols=[f"SYNTH{i}" for i in range(51)])
        raise AssertionError("more than 50 quote tokens must be rejected")
    except ProviderUnavailable:
        pass
    assert len(fake.calls) == 1 and fake.calls[0][1].endswith("loginByPassword")


def test_10_websocket_stream_is_explicitly_not_implemented_in_p1():
    fake = FakeTransport()
    provider = make_provider(fake)
    try:
        list(provider.stream_quotes(exchange="NSE", symbols=["SYNTHCO"]))
        raise AssertionError("P1 must not claim an unimplemented stream")
    except ProviderUnavailable as exc:
        assert "not implemented" in str(exc).lower()
    assert len(fake.calls) == 1 and fake.calls[0][1].endswith("loginByPassword")


def test_11_capabilities_do_not_claim_adjustment_or_streaming_support():
    fake = FakeTransport()
    provider = make_provider(fake)
    caps = {item.capability: item for item in provider.capabilities()}
    assert caps["fetch_ohlcv"].supported is True
    assert caps["fetch_quotes"].supported is True
    assert caps["fetch_intraday"].supported is True
    assert caps["fetch_instruments"].supported is True
    assert caps["stream_quotes"].supported is False
    assert caps["adjusted_history"].supported is False


def test_12_invalid_ohlcv_values_fail_closed():
    fake = FakeTransport(candle_rows=[
        ["2026-12-22T09:15:00+05:30", -1, 105, -2, 104, 1234]
    ])
    provider = make_provider(fake)
    try:
        provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY,
                             symbol="SYNTHCO")
        raise AssertionError("invalid negative OHLC values must be rejected")
    except ProviderUnavailable as exc:
        assert "invalid OHLCV" in str(exc)


def test_13_missing_quote_timestamp_is_unavailable():
    fake = FakeTransport(quote_rows=[{
        "exchange": "NSE", "tradingSymbol": "SYNTHCO-EQ",
        "symbolToken": "12345", "ltp": 104.0,
    }])
    provider = make_provider(fake)
    try:
        provider.fetch_quotes(exchange="NSE", symbols=["SYNTHCO"])
        raise AssertionError("missing exchange timestamp must be rejected")
    except ProviderUnavailable as exc:
        assert "timestamp" in str(exc).lower()


def test_14_symbol_and_isin_mismatch_is_rejected():
    fake = FakeTransport()
    provider = make_provider(fake)
    try:
        provider.fetch_ohlcv(exchange="NSE", start=DAY, end=DAY,
                             symbol="SYNTHCO", isin="INE999Z99999")
        raise AssertionError("mismatched symbol/ISIN must be rejected")
    except ProviderUnavailable as exc:
        assert "identity mismatch" in str(exc)


def test_15_epoch_exchange_timestamp_is_parsed_as_aware_ist():
    from stock_intel.angel_provider import AngelProvider
    parsed = AngelProvider._parse_timestamp("1797921000")
    assert parsed.tzinfo is not None
    assert parsed.utcoffset() == dt.timedelta(hours=5, minutes=30)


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
    sys.exit(1 if failed else 0)
