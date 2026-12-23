"""Read-only NSE MCP market-data adapter (P1.5).

Only the explicitly allowlisted read-only tools are callable. No broker
credentials, order routes, undocumented endpoints, retries or data fallback
are used. Historical OHLCV is explicitly raw/unadjusted.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from .market_data import (
    DataStatus,
    MarketDataProvider,
    OHLCVBar,
    ProviderCapability,
    ProviderUnavailable,
    Quote,
)

BHAVCOPY_URL = "https://mcp.nseindia.in/bhavcopy/cm/mcp"
CMMKT_URL = "https://mcp.nseindia.in/cmmkt/mcp"
PROTOCOL_VERSION = "2025-11-25"
SOURCE_HISTORY = "nse mcp bhavcopy"
SOURCE_QUOTE = "nse mcp cmmkt"
MIN_REQUEST_INTERVAL_SECONDS = 1.0
MAX_HISTORY_DAYS = 93

# Fixed allowlist: never invoke arbitrary tools returned by a remote server.
READ_ONLY_TOOLS = {
    BHAVCOPY_URL: frozenset({"get_stock_history"}),
    CMMKT_URL: frozenset({
        "cm_get_stock_quote",
        "cm_get_equity_stocks",
        "cm_get_data_status",
        "cm_get_allstocks_status",
    }),
}

Transport = Callable[..., Any]


def _default_transport(
    method: str,
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, Any] | None = None,
    timeout: int = 20,
) -> Any:
    body = None if json_body is None else json.dumps(json_body).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # A block/rate limit is terminal. Do not retry or switch data sources.
        raise ProviderUnavailable(
            f"NSE MCP UNAVAILABLE: HTTP {exc.code}"
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProviderUnavailable(
            f"NSE MCP UNAVAILABLE: transport failure ({type(exc).__name__})"
        ) from None
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed JSON-RPC response") from None


class NseMcpProvider(MarketDataProvider):
    """NSE MCP adapter with strict allowlisting and explicit data freshness."""

    name = "nse-mcp"
    kind = "exchange"

    def __init__(
        self,
        *,
        transport: Transport | None = None,
        now: Callable[[], dt.datetime] | None = None,
        sleep: Callable[[float], None] | None = None,
        monotonic: Callable[[], float] | None = None,
    ) -> None:
        self._transport = transport or _default_transport
        self._now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self._request_id = 0
        self._initialized: set[str] = set()
        self._server_tools: dict[str, dict[str, dict[str, Any]]] = {}
        self._last_request: dict[str, float] = {}

    def _headers(self, endpoint: str) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if endpoint in self._initialized:
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        return headers

    def _post(self, endpoint: str, body: dict[str, Any]) -> Any:
        previous = self._last_request.get(endpoint)
        current = self._monotonic()
        if previous is not None:
            remaining = MIN_REQUEST_INTERVAL_SECONDS - (current - previous)
            if remaining > 0:
                self._sleep(remaining)
        self._last_request[endpoint] = self._monotonic()
        try:
            return self._transport(
                "POST", endpoint, headers=self._headers(endpoint),
                json_body=body, timeout=20,
            )
        except ProviderUnavailable:
            raise
        except Exception as exc:
            raise ProviderUnavailable(
                f"NSE MCP UNAVAILABLE: transport failure ({type(exc).__name__})"
            ) from None

    def _rpc(self, endpoint: str, method: str, params: dict[str, Any] | None = None) -> Any:
        self._request_id += 1
        request_id = self._request_id
        body: dict[str, Any] = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            body["params"] = params
        response = self._post(endpoint, body)
        if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed JSON-RPC envelope")
        if response.get("id") != request_id:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: mismatched JSON-RPC response id")
        if response.get("error") is not None:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: JSON-RPC request failed")
        if "result" not in response:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: JSON-RPC result missing")
        return response["result"]

    def _initialize(self, endpoint: str) -> None:
        if endpoint in self._initialized:
            return
        result = self._rpc(endpoint, "initialize", {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "market-data-scanner", "version": "1.5"},
        })
        if not isinstance(result, dict):
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed initialize result")
        if result.get("protocolVersion") != PROTOCOL_VERSION:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: unsupported MCP protocol version")
        self._initialized.add(endpoint)
        self._post(endpoint, {
            "jsonrpc": "2.0", "method": "notifications/initialized",
        })
        listing = self._rpc(endpoint, "tools/list")
        tools = listing.get("tools") if isinstance(listing, dict) else None
        if not isinstance(tools, list):
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed tools/list response")
        discovered: dict[str, dict[str, Any]] = {}
        for tool in tools:
            if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                discovered[tool["name"]] = tool
        self._server_tools[endpoint] = discovered

    def call_tool(self, endpoint: str, name: str, arguments: dict[str, Any]) -> Any:
        allowed = READ_ONLY_TOOLS.get(endpoint, frozenset())
        if name not in allowed or name == "force_gc":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: tool is not in the read-only allowlist")
        self._initialize(endpoint)
        metadata = self._server_tools.get(endpoint, {}).get(name)
        annotations = metadata.get("annotations", {}) if isinstance(metadata, dict) else {}
        if not isinstance(annotations, dict) or annotations.get("readOnlyHint") is not True:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: tool is not verified read-only")
        result = self._rpc(endpoint, "tools/call", {
            "name": name,
            "arguments": dict(arguments),
        })
        if not isinstance(result, dict) or result.get("isError") is True:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: tool call failed")
        structured = result.get("structuredContent")
        if isinstance(structured, (dict, list)):
            return structured
        content = result.get("content")
        if not isinstance(content, list):
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed tool content")
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "text":
                continue
            value = item.get("text")
            if not isinstance(value, str):
                continue
            try:
                decoded = json.loads(value)
            except json.JSONDecodeError:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed tool content") from None
            if isinstance(decoded, (dict, list)):
                return decoded
        raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed tool content")

    @staticmethod
    def _date(value: Any, label: str) -> dt.date:
        if isinstance(value, dt.datetime):
            return value.date()
        if isinstance(value, dt.date):
            return value
        if isinstance(value, str):
            try:
                return dt.date.fromisoformat(value[:10])
            except ValueError:
                pass
        raise ProviderUnavailable(f"NSE MCP UNAVAILABLE: invalid {label}")

    @staticmethod
    def _timestamp(value: Any) -> dt.datetime:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                return dt.datetime.fromtimestamp(float(value), tz=dt.timezone.utc)
            except (OverflowError, OSError, ValueError):
                pass
        if isinstance(value, str):
            try:
                parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
                if parsed.tzinfo is not None:
                    return parsed
            except ValueError:
                pass
        raise ProviderUnavailable("NSE MCP UNAVAILABLE: source timestamp missing or invalid")

    @staticmethod
    def _number(value: Any, label: str) -> float:
        if isinstance(value, bool):
            raise ProviderUnavailable(f"NSE MCP UNAVAILABLE: invalid {label}")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ProviderUnavailable(f"NSE MCP UNAVAILABLE: invalid {label}") from None
        if not math.isfinite(number):
            raise ProviderUnavailable(f"NSE MCP UNAVAILABLE: invalid {label}")
        return number

    @staticmethod
    def _rows(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list) and all(isinstance(row, dict) for row in payload):
            return payload
        if isinstance(payload, dict):
            for key in ("data", "stocks", "rows", "results"):
                rows = payload.get(key)
                if isinstance(rows, list) and all(isinstance(row, dict) for row in rows):
                    return rows
        raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed data rows")

    def fetch_ohlcv(
        self, *, exchange: str, start: dt.date, end: dt.date,
        isin: str = "", symbol: str = "", interval: str = "1d",
    ) -> list[OHLCVBar]:
        if exchange.upper() != "NSE":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: NSE exchange only")
        if interval != "1d":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: daily history only")
        start_day, end_day = self._date(start, "start date"), self._date(end, "end date")
        if end_day < start_day or (end_day - start_day).days > MAX_HISTORY_DAYS:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: history window exceeds three months")
        if not symbol.strip():
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: symbol is required")
        months = max(1, min(3, math.ceil(((end_day - start_day).days + 1) / 30)))
        payload = self.call_tool(BHAVCOPY_URL, "get_stock_history", {
            "symbol": symbol.strip().upper(),
            "months": months,
            "endDate": end_day.isoformat(),
        })
        rows = self._rows(payload)
        retrieved = self._now()
        if retrieved.tzinfo is None:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: retrieval clock must be timezone-aware")
        bars: list[OHLCVBar] = []
        for row in rows:
            day_value = row.get("date") or row.get("tradingDate") or row.get("timestamp")
            trading_day = self._date(day_value, "history date")
            if not start_day <= trading_day <= end_day:
                continue
            open_ = self._number(row.get("open"), "open")
            high = self._number(row.get("high"), "high")
            low = self._number(row.get("low"), "low")
            close = self._number(row.get("close"), "close")
            volume = self._number(row.get("volume"), "volume")
            if min(open_, high, low, close) <= 0 or volume < 0 or high < max(open_, low, close) or low > min(open_, high, close):
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid OHLCV values")
            row_isin = str(row.get("isin") or (payload.get("isin", "") if isinstance(payload, dict) else ""))
            if isin and row_isin and row_isin != isin:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: instrument identity mismatch")
            bars.append(OHLCVBar(
                exchange="NSE", trading_date=trading_day,
                open=open_, high=high, low=low, close=close, volume=volume,
                source=SOURCE_HISTORY, retrieved_at=retrieved,
                isin=row_isin, symbol=str(row.get("symbol") or symbol.strip().upper()),
                security_code=str(row.get("securityCode") or ""),
                adjustment_status="UNADJUSTED", interval="1d",
                status=DataStatus.SECONDARY,
            ))
        return sorted(bars, key=lambda bar: bar.trading_date)

    def fetch_quotes(self, *, exchange: str, symbols: list[str]) -> list[Quote]:
        if exchange.upper() != "NSE":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: NSE exchange only")
        if not symbols:
            return []
        if any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols):
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid symbol")
        status_payload = self.call_tool(CMMKT_URL, "cm_get_data_status", {})
        status_data = status_payload if isinstance(status_payload, dict) else {}
        refresh_minutes = self._number(
            status_data.get("refreshIntervalMinutes", 1), "refresh interval"
        )
        if refresh_minutes <= 0:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid refresh interval")
        retrieved = self._now()
        if retrieved.tzinfo is None:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: retrieval clock must be timezone-aware")
        quotes: list[Quote] = []
        for requested in symbols:
            payload = self.call_tool(CMMKT_URL, "cm_get_stock_quote", {
                "symbol": requested.strip().upper(),
            })
            if not isinstance(payload, dict):
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed quote")
            price = self._number(payload.get("ltp"), "last price")
            if price <= 0:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid last price")
            observed = self._timestamp(payload.get("latestTimestamp"))
            delay = max(0.0, (retrieved - observed).total_seconds())
            freshness_limit = refresh_minutes * 60.0
            status = DataStatus.STALE if delay > freshness_limit else DataStatus.SECONDARY
            quotes.append(Quote(
                exchange="NSE", symbol=str(payload.get("symbol") or requested.strip().upper()),
                last_price=price, observed_at=observed, source=SOURCE_QUOTE,
                retrieved_at=retrieved, isin=str(payload.get("isin") or ""),
                security_code=str(payload.get("securityCode") or ""),
                status=status, delay_seconds=delay,
            ))
        return quotes

    def fetch_intraday(
        self, *, exchange: str, symbol: str, day: dt.date, interval: str = "5m"
    ) -> list[OHLCVBar]:
        raise ProviderUnavailable(
            "NSE MCP UNAVAILABLE: intraday data is not supported by this provider"
        )

    def fetch_instruments(self, *, exchange: str) -> list[dict]:
        if exchange.upper() != "NSE":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: NSE exchange only")
        payload = self.call_tool(CMMKT_URL, "cm_get_equity_stocks", {
            "limit": 5000,
            "symbolFilter": "",
        })
        rows = self._rows(payload)
        instruments: list[dict] = []
        for row in rows:
            symbol = row.get("symbol") or row.get("tradingSymbol")
            if not isinstance(symbol, str) or not symbol.strip():
                continue
            instruments.append({
                "exchange": "NSE",
                "symbol": symbol.strip().removesuffix("-EQ"),
                "name": str(row.get("name") or row.get("companyName") or ""),
                "isin": str(row.get("isin") or ""),
                "security_code": str(row.get("securityCode") or row.get("symbolToken") or ""),
                "source": SOURCE_QUOTE,
            })
        return instruments

    def capabilities(self) -> list[ProviderCapability]:
        return [
            ProviderCapability(self.name, "fetch_ohlcv", True,
                               "Daily NSE Bhavcopy history; raw/unadjusted prices only",
                               source=SOURCE_HISTORY),
            ProviderCapability(self.name, "fetch_quotes", True,
                               "CMMKT cached quote with source timestamp and measured age; not tick-live",
                               source=SOURCE_QUOTE),
            ProviderCapability(self.name, "fetch_intraday", False,
                               "Intraday bars are not exposed by this adapter",
                               source=SOURCE_QUOTE),
            ProviderCapability(self.name, "fetch_instruments", True,
                               "Dynamic NSE equity list from CMMKT",
                               source=SOURCE_QUOTE),
            ProviderCapability(self.name, "tick_live_quotes", False,
                               "CMMKT refreshes on a cache cadence; not a tick feed",
                               source=SOURCE_QUOTE),
        ]
