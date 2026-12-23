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
from zoneinfo import ZoneInfo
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
MAX_QUOTE_FRESHNESS_SECONDS = 900
MAX_FUTURE_CLOCK_SKEW_SECONDS = 60
IST = ZoneInfo("Asia/Kolkata")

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
        session_open: dt.time | str = dt.time(9, 15),
        session_close: dt.time | str = dt.time(15, 30),
        session_timezone: dt.tzinfo | str = IST,
        session_weekdays: frozenset[int] = frozenset(range(5)),
    ) -> None:
        self._transport = transport or _default_transport
        self._now = now or (lambda: dt.datetime.now(dt.timezone.utc))
        self._sleep = sleep or time.sleep
        self._monotonic = monotonic or time.monotonic
        self._session_open = self._parse_session_time(session_open, "session_open")
        self._session_close = self._parse_session_time(session_close, "session_close")
        if self._session_open >= self._session_close:
            raise ValueError("session_open must be earlier than session_close")
        self._session_timezone = (
            ZoneInfo(session_timezone) if isinstance(session_timezone, str)
            else session_timezone
        )
        if not isinstance(self._session_timezone, dt.tzinfo):
            raise ValueError("session_timezone must be a timezone or IANA timezone name")
        if (not isinstance(session_weekdays, (set, frozenset, tuple, list))
                or not session_weekdays
                or any(isinstance(day, bool) or not isinstance(day, int) or day < 0 or day > 6
                       for day in session_weekdays)):
            raise ValueError("session_weekdays must contain weekday integers from 0 to 6")
        self._session_weekdays = frozenset(session_weekdays)
        self._request_id = 0
        self._initialized: set[str] = set()
        self._server_tools: dict[str, dict[str, dict[str, Any]]] = {}
        self._last_request: dict[str, float] = {}
        self._blocked_reason: str | None = None

    @staticmethod
    def _parse_session_time(value: dt.time | str, label: str) -> dt.time:
        if isinstance(value, str):
            try:
                value = dt.time.fromisoformat(value)
            except ValueError:
                raise ValueError(f"{label} must be an ISO local time") from None
        if not isinstance(value, dt.time) or value.tzinfo is not None:
            raise ValueError(f"{label} must be a timezone-naive local time")
        return value

    def _market_closed(self, instant: dt.datetime) -> bool:
        if not isinstance(instant, dt.datetime) or instant.tzinfo is None:
            raise ProviderUnavailable(
                "NSE MCP UNAVAILABLE: market-session clock must be timezone-aware"
            )
        local = instant.astimezone(self._session_timezone)
        return (
            local.weekday() not in self._session_weekdays
            or not (self._session_open <= local.timetz().replace(tzinfo=None) < self._session_close)
        )

    def _headers(self, endpoint: str) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        if endpoint in self._initialized:
            headers["MCP-Protocol-Version"] = PROTOCOL_VERSION
        return headers

    def _post(self, endpoint: str, body: dict[str, Any]) -> Any:
        if self._blocked_reason:
            raise ProviderUnavailable(
                "NSE MCP UNAVAILABLE: provider instance latched after HTTP "
                + self._blocked_reason
            )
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
        except ProviderUnavailable as exc:
            message = str(exc)
            if "HTTP 403" in message or "HTTP 429" in message:
                self._blocked_reason = "403" if "HTTP 403" in message else "429"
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
        discovered: dict[str, dict[str, Any]] = {}
        cursor: str | None = None
        seen_cursors: set[str] = set()
        for _ in range(100):
            listing = self._rpc(endpoint, "tools/list", {"cursor": cursor} if cursor else None)
            tools = listing.get("tools") if isinstance(listing, dict) else None
            if not isinstance(tools, list):
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed tools/list response")
            for tool in tools:
                if isinstance(tool, dict) and isinstance(tool.get("name"), str):
                    discovered[tool["name"]] = tool
            next_cursor = listing.get("nextCursor")
            if next_cursor is None:
                break
            if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid tools/list pagination cursor")
            seen_cursors.add(next_cursor)
            cursor = next_cursor
        else:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: tools/list pagination limit exceeded")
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
        parsed: dt.datetime | None = None
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                parsed = dt.datetime.fromtimestamp(float(value), tz=dt.timezone.utc)
            except (OverflowError, OSError, ValueError):
                parsed = None
        elif isinstance(value, str):
            try:
                parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            except ValueError:
                parsed = None
        if parsed is None:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: source timestamp missing or invalid")
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=IST)
        return parsed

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
        retrieved = self._now()
        if retrieved.tzinfo is None:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: retrieval clock must be timezone-aware")
        requested_symbol = symbol.strip().upper()
        collected: dict[dt.date, OHLCVBar] = {}
        cursor_end = end_day
        seen_cursors: set[dt.date] = set()
        for _ in range(12):
            payload = self.call_tool(BHAVCOPY_URL, "get_stock_history", {
                "symbol": requested_symbol, "months": months,
                "endDate": cursor_end.isoformat(),
            })
            if isinstance(payload, dict):
                payload_symbol = payload.get("symbol")
                if isinstance(payload_symbol, str) and payload_symbol.strip().upper() != requested_symbol:
                    raise ProviderUnavailable("NSE MCP UNAVAILABLE: history symbol mismatch")
            rows = self._rows(payload)
            for row in rows:
                row_symbol = row.get("symbol") or row.get("tradingSymbol")
                if isinstance(row_symbol, str) and row_symbol.strip().upper().removesuffix("-EQ") != requested_symbol.removesuffix("-EQ"):
                    raise ProviderUnavailable("NSE MCP UNAVAILABLE: history row symbol mismatch")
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
                collected[trading_day] = OHLCVBar(
                    exchange="NSE", trading_date=trading_day,
                    open=open_, high=high, low=low, close=close, volume=volume,
                    source=SOURCE_HISTORY, retrieved_at=retrieved,
                    isin=row_isin, symbol=requested_symbol,
                    security_code=str(row.get("securityCode") or ""),
                    adjustment_status="UNADJUSTED", interval="1d",
                    status=DataStatus.SECONDARY,
                )
            next_end = payload.get("next_end_date") if isinstance(payload, dict) else None
            if next_end in (None, ""):
                break
            next_day = self._date(next_end, "history pagination cursor")
            if next_day >= cursor_end or next_day in seen_cursors:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid history pagination cursor")
            seen_cursors.add(next_day)
            cursor_end = next_day
            if cursor_end < start_day:
                break
        else:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: history pagination limit exceeded")
        return sorted(collected.values(), key=lambda bar: bar.trading_date)

    def fetch_quotes(self, *, exchange: str, symbols: list[str]) -> list[Quote]:
        if exchange.upper() != "NSE":
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: NSE exchange only")
        if not symbols:
            return []
        if any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols):
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid symbol")
        status_payload = self.call_tool(CMMKT_URL, "cm_get_data_status", {})
        status_data = status_payload if isinstance(status_payload, dict) else {}
        raw_interval = status_data.get("crawlIntervalMinutes")
        interval_valid = raw_interval is not None
        refresh_minutes = 0.0
        if interval_valid:
            try:
                refresh_minutes = self._number(raw_interval, "refresh interval")
                interval_valid = refresh_minutes > 0
            except ProviderUnavailable:
                interval_valid = False
        freshness_limit = min(refresh_minutes * 60.0, MAX_QUOTE_FRESHNESS_SECONDS) if interval_valid else 0.0
        retrieved = self._now()
        if retrieved.tzinfo is None:
            raise ProviderUnavailable("NSE MCP UNAVAILABLE: retrieval clock must be timezone-aware")
        retrieved_utc = retrieved.astimezone(dt.timezone.utc)
        quotes: list[Quote] = []
        for requested in symbols:
            requested_symbol = requested.strip().upper()
            payload = self.call_tool(CMMKT_URL, "cm_get_stock_quote", {
                "symbol": requested_symbol,
            })
            if not isinstance(payload, dict):
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed quote")
            stock = payload.get("stock")
            if not isinstance(stock, dict):
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: malformed nested quote stock")
            actual_symbol = stock.get("symbol")
            if not isinstance(actual_symbol, str) or actual_symbol.strip().upper().removesuffix("-EQ") != requested_symbol.removesuffix("-EQ"):
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: quote symbol mismatch")
            price = self._number(stock.get("lastTradedPrice"), "last price")
            if price <= 0:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: invalid last price")
            observed = self._timestamp(stock.get("latestTimestamp"))
            observed_age = (retrieved_utc - observed.astimezone(dt.timezone.utc)).total_seconds()
            if observed_age < -MAX_FUTURE_CLOCK_SKEW_SECONDS:
                raise ProviderUnavailable("NSE MCP UNAVAILABLE: quote timestamp is in the future")
            delay = max(0.0, observed_age)
            cache_age = None
            if payload.get("updatedAt") is not None:
                cache_age = (retrieved_utc - self._timestamp(payload["updatedAt"]).astimezone(dt.timezone.utc)).total_seconds()
                if cache_age < -MAX_FUTURE_CLOCK_SKEW_SECONDS:
                    raise ProviderUnavailable("NSE MCP UNAVAILABLE: quote cache timestamp is in the future")
            stale = (
                not interval_valid or delay > freshness_limit
                or (cache_age is not None and cache_age > freshness_limit)
            )
            quotes.append(Quote(
                exchange="NSE", symbol=actual_symbol.strip().upper(),
                last_price=price, observed_at=observed, source=SOURCE_QUOTE,
                retrieved_at=retrieved, isin=str(stock.get("isin") or ""),
                security_code=str(stock.get("securityCode") or ""),
                status=DataStatus.STALE if stale else DataStatus.SECONDARY,
                delay_seconds=delay,
                market_closed=self._market_closed(retrieved),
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
