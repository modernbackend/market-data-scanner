"""Read-only Angel One SmartAPI market-data adapter with runtime TOTP login.

Credentials are captured from process environment at construction time.
Authentication mints a JWT through loginByPassword; the adapter exposes only
market-data routes. Tests inject a deterministic transport and never make
network calls.
"""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import hashlib
import hmac
import json
import math
import os
import struct
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

from .market_data import (
    BrokerDataProvider,
    DataStatus,
    OHLCVBar,
    ProviderCapability,
    ProviderUnavailable,
    Quote,
)

SOURCE = "angelone smartapi"
MASTER_URL = (
    "https://margincalculator.angelone.in/OpenAPI_File/files/"
    "OpenAPIScripMaster.json"
)
CANDLE_URL = (
    "https://apiconnect.angelone.in/rest/secure/angelbroking/"
    "historical/v1/getCandleData"
)
QUOTE_URL = (
    "https://apiconnect.angelone.in/rest/secure/angelbroking/"
    "market/v1/quote/"
)
LOGIN_URL = (
    "https://apiconnect.angelone.in/rest/auth/angelbroking/"
    "user/v1/loginByPassword"
)
IST = ZoneInfo("Asia/Kolkata")
BASE_ENV_NAMES = (
    "ANGELONE_API_KEY",
    "ANGELONE_CLIENT_LOCAL_IP",
    "ANGELONE_CLIENT_PUBLIC_IP",
    "ANGELONE_MAC_ADDRESS",
)
LOGIN_ENV_NAMES = (
    "ANGELONE_CLIENT_CODE",
    "ANGELONE_MPIN",
    "ANGELONE_TOTP_SECRET",
)
LEGACY_JWT_ENV = "ANGELONE_JWT_TOKEN"
TOTP_PERIOD_SECONDS = 30
TOTP_DIGITS = 6
EXCHANGE_SEGMENTS = {"NSE": "nse_cm", "BSE": "bse_cm"}
INTERVALS = {
    "1m": "ONE_MINUTE",
    "3m": "THREE_MINUTE",
    "5m": "FIVE_MINUTE",
    "10m": "TEN_MINUTE",
    "15m": "FIFTEEN_MINUTE",
    "30m": "THIRTY_MINUTE",
    "1h": "ONE_HOUR",
    "1d": "ONE_DAY",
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
    """Small stdlib HTTP transport; injectable for all tests."""
    body = None if json_body is None else json.dumps(json_body).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, response_headers, newurl):
                return None

        opener = urllib.request.build_opener(NoRedirectHandler())
        with opener.open(request, timeout=timeout) as response:
            raw = response.read()
    except urllib.error.HTTPError as exc:
        # Do not retry blocked/rate-limited requests or expose response bodies.
        raise ProviderUnavailable(
            f"Angel One SmartAPI UNAVAILABLE: HTTP {exc.code}"
        ) from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ProviderUnavailable(
            f"Angel One SmartAPI UNAVAILABLE: transport failure ({type(exc).__name__})"
        ) from None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ProviderUnavailable(
            "Angel One SmartAPI UNAVAILABLE: malformed JSON response"
        ) from None


class AngelProvider(BrokerDataProvider):
    """Read-only SmartAPI provider; login secrets are environment-only.

    A pre-minted JWT remains accepted for backwards compatibility with P1.
    When no JWT is supplied, client code, MPIN and TOTP seed are required and
    authenticate() mints a short-lived JWT at runtime.
    """

    name = "angelone"
    kind = "broker"
    connected = False

    def __init__(
        self,
        *,
        transport: Transport | None = None,
        now: Callable[[], dt.datetime] | None = None,
    ) -> None:
        missing = [key for key in BASE_ENV_NAMES if not os.environ.get(key, "").strip()]
        has_legacy_jwt = bool(os.environ.get(LEGACY_JWT_ENV, "").strip())
        required_auth = () if has_legacy_jwt else LOGIN_ENV_NAMES
        missing.extend(key for key in required_auth if not os.environ.get(key, "").strip())
        if missing:
            raise ProviderUnavailable(
                "Angel One SmartAPI configuration UNAVAILABLE; missing environment "
                "variables: " + ", ".join(missing)
            )
        self._api_key = os.environ["ANGELONE_API_KEY"].strip()
        self._jwt_token: str | None = (
            os.environ.get(LEGACY_JWT_ENV, "").strip() or None
        )
        self._auth_failed = False
        self._local_ip = os.environ["ANGELONE_CLIENT_LOCAL_IP"].strip()
        self._public_ip = os.environ["ANGELONE_CLIENT_PUBLIC_IP"].strip()
        self._mac_address = os.environ["ANGELONE_MAC_ADDRESS"].strip()
        self._transport = transport or _default_transport
        self._now = now or (lambda: dt.datetime.now(tz=IST))
        self._instrument_cache: list[dict[str, Any]] | None = None

    def __repr__(self) -> str:
        return "AngelProvider(name='angelone', credentials='<redacted>')"

    def authenticate(self, credential_ref: str) -> None:
        """Mint a SmartAPI JWT using runtime-only MPIN and RFC 6238 TOTP.

        credential_ref is a non-secret vault/reference label required by the
        provider interface; secret values are read only from process env.
        """
        # A JWT-only legacy configuration remains a no-op. If login
        # credentials are also available at call time, prefer the P2 login
        # path so explicit re-authentication can replace (or clear) a stale JWT.
        login_credentials_available = all(
            os.environ.get(key, "").strip() for key in LOGIN_ENV_NAMES
        )
        if self._jwt_token and not login_credentials_available:
            return
        if self._auth_failed:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: login is latched after a previous failure"
            )
        if not isinstance(credential_ref, str) or not credential_ref.strip():
            self._auth_failed = True
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: credential reference is required"
            )
        client_code = os.environ.get("ANGELONE_CLIENT_CODE", "").strip()
        mpin = os.environ.get("ANGELONE_MPIN", "").strip()
        totp_secret = os.environ.get("ANGELONE_TOTP_SECRET", "").strip()
        if not client_code or not mpin or not totp_secret:
            self._auth_failed = True
            raise ProviderUnavailable(
                "Angel One SmartAPI configuration UNAVAILABLE: login credentials missing"
            )
        self._jwt_token = None
        totp = None
        try:
            totp = self._generate_totp(totp_secret, self._now())
            payload = self._request(
                "POST", LOGIN_URL,
                json_body={"clientcode": client_code, "password": mpin, "totp": totp},
                headers=self._base_headers(),
            )
            data = payload.get("data") if isinstance(payload, dict) else None
            token = data.get("jwtToken") if isinstance(data, dict) else None
            if not isinstance(token, str) or not token.strip():
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: login response did not contain a JWT"
                )
            token = token.strip()
            if token.lower().startswith("bearer "):
                token = token[7:].strip()
            if not token:
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: login response contained an empty JWT"
                )
            self._jwt_token = token
        except ProviderUnavailable:
            self._jwt_token = None
            self._auth_failed = True
            raise
        finally:
            client_code = mpin = totp_secret = totp = None

    @staticmethod
    def _generate_totp(secret: str, now: dt.datetime) -> str:
        """Generate a six-digit RFC 6238 TOTP (HMAC-SHA1, 30-second step)."""
        if not isinstance(now, dt.datetime) or now.tzinfo is None:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: authentication clock must be timezone-aware"
            )
        try:
            compact = "".join(secret.split()).upper()
            key = base64.b32decode(
                compact + "=" * ((8 - len(compact) % 8) % 8),
                casefold=True,
            )
        except (binascii.Error, ValueError):
            raise ProviderUnavailable(
                "Angel One SmartAPI configuration UNAVAILABLE: invalid TOTP secret"
            ) from None
        if not key:
            raise ProviderUnavailable(
                "Angel One SmartAPI configuration UNAVAILABLE: invalid TOTP secret"
            )
        counter = int(now.timestamp()) // TOTP_PERIOD_SECONDS
        digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
        offset = digest[-1] & 0x0F
        binary = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
        return str(binary % (10 ** TOTP_DIGITS)).zfill(TOTP_DIGITS)

    def disconnect(self) -> None:
        """Discard the in-memory JWT; no refresh token is retained."""
        self._jwt_token = None

    def stream_quotes(self, *, exchange: str, symbols: list[str]):
        raise ProviderUnavailable(
            "Angel One SmartAPI WebSocket streaming not implemented in P1"
        )

    def _base_headers(self) -> dict[str, str]:
        """Headers shared by login and data calls; contain no bearer token."""
        return {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-PrivateKey": self._api_key,
            "X-UserType": "USER",
            "X-SourceID": "WEB",
            "X-ClientLocalIP": self._local_ip,
            "X-ClientPublicIP": self._public_ip,
            "X-MACAddress": self._mac_address,
        }

    def _headers(self) -> dict[str, str]:
        if not self._jwt_token:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: authenticate before requesting market data"
            )
        headers = self._base_headers()
        headers["Authorization"] = "Bearer " + self._jwt_token
        return headers

    def _request(
        self,
        method: str,
        url: str,
        *,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        try:
            response = self._transport(
                method, url, headers=headers if headers is not None else self._headers(),
                json_body=json_body, timeout=20
            )
        except ProviderUnavailable:
            raise
        except Exception as exc:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: transport error "
                f"({type(exc).__name__})"
            ) from None
        if isinstance(response, dict) and "status" in response and response["status"] is not True:
            if url == LOGIN_URL:
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: login rejected by provider"
                )
            code = str(response.get("errorcode") or "provider_error")
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: provider rejected request ({code})"
            )
        if response is None:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: empty response"
            )
        return response

    def _instruments(self) -> list[dict[str, Any]]:
        if self._instrument_cache is None:
            # Public instrument master: never attach broker credentials or JWT.
            payload = self._request(
                "GET", MASTER_URL, headers={"Accept": "application/json"}
            )
            if not isinstance(payload, list):
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: malformed instrument master"
                )
            self._instrument_cache = payload
        return self._instrument_cache

    def fetch_instruments(self, *, exchange: str) -> list[dict]:
        exchange = exchange.upper()
        segment = EXCHANGE_SEGMENTS.get(exchange)
        if segment is None:
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: unsupported exchange {exchange}"
            )
        rows = []
        for item in self._instruments():
            if str(item.get("exch_seg", "")).lower() != segment:
                continue
            token = str(item.get("token", "")).strip()
            raw_symbol = str(item.get("name") or item.get("symbol") or "").strip()
            trading_symbol = str(item.get("symbol") or "").strip()
            if not token or not trading_symbol:
                continue
            rows.append({
                "exchange": exchange,
                "symbol": raw_symbol.upper(),
                "trading_symbol": trading_symbol.upper(),
                "security_code": token,
                "isin": str(item.get("isin") or "").strip(),
                "series": str(item.get("series") or "").strip(),
                "source": SOURCE,
            })
        return rows

    def _instrument(self, exchange: str, symbol: str) -> dict[str, Any]:
        wanted = symbol.strip().upper()
        if not wanted:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: symbol is required"
            )
        matches = [
            row for row in self.fetch_instruments(exchange=exchange)
            if row["symbol"] == wanted
            or row["trading_symbol"] == wanted
            or row["trading_symbol"].removesuffix("-EQ") == wanted
        ]
        if len(matches) != 1:
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: instrument mapping "
                f"for {exchange}:{wanted} is {'ambiguous' if matches else 'missing'}"
            )
        return matches[0]

    @staticmethod
    def _parse_timestamp(value: Any) -> dt.datetime:
        if not isinstance(value, str) or not value.strip():
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: source timestamp missing"
            )
        raw = value.strip()
        try:
            parsed = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
            for pattern in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
                try:
                    parsed = dt.datetime.strptime(raw, pattern)
                    break
                except ValueError:
                    continue
            if parsed is None:
                # Some SmartAPI payload variants encode exchange time as
                # Unix seconds (or milliseconds) rather than ISO text.
                try:
                    epoch = float(raw)
                    if not math.isfinite(epoch):
                        raise ValueError
                    if abs(epoch) >= 100_000_000_000:
                        epoch /= 1000.0
                    parsed = dt.datetime.fromtimestamp(epoch, tz=IST)
                except (ValueError, OverflowError, OSError):
                    raise ProviderUnavailable(
                        "Angel One SmartAPI UNAVAILABLE: invalid source timestamp"
                    ) from None
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=IST)
        return parsed

    @staticmethod
    def _number(value: Any, field: str) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: invalid {field}"
            ) from None
        if not math.isfinite(number):
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: invalid {field}"
            )
        return number

    def fetch_ohlcv(
        self,
        *,
        exchange: str,
        start: dt.date,
        end: dt.date,
        isin: str = "",
        symbol: str = "",
        interval: str = "1d",
    ) -> list[OHLCVBar]:
        exchange = exchange.upper()
        if end < start:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: end date precedes start date"
            )
        interval_code = INTERVALS.get(interval.lower())
        if interval_code is None:
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: unsupported interval {interval}"
            )
        instrument = self._instrument(exchange, symbol) if symbol else None
        if instrument is None and isin:
            matches = [
                row for row in self.fetch_instruments(exchange=exchange)
                if row["isin"] == isin
            ]
            if len(matches) == 1:
                instrument = matches[0]
        if instrument is None:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: instrument mapping required"
            )
        if isin and instrument["isin"] and instrument["isin"] != isin:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: symbol/ISIN identity mismatch"
            )
        payload = self._request("POST", CANDLE_URL, json_body={
            "exchange": exchange,
            "symboltoken": instrument["security_code"],
            "interval": interval_code,
            "fromdate": start.strftime("%Y-%m-%d 09:00"),
            "todate": end.strftime("%Y-%m-%d 15:30"),
        })
        rows = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: malformed candle response"
            )
        retrieved = self._now()
        bars = []
        for row in rows:
            if not isinstance(row, (list, tuple)) or len(row) < 6:
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: malformed candle row"
                )
            observed = self._parse_timestamp(row[0])
            values = [self._number(row[i], field) for i, field in
                      zip(range(1, 6), ("open", "high", "low", "close", "volume"))]
            open_, high, low, close, volume = values
            if (min(open_, high, low, close) <= 0 or volume < 0
                    or low > min(open_, close)
                    or high < max(open_, close)
                    or high < low):
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: invalid OHLCV values/relationships"
                )
            if start <= observed.date() <= end:
                bars.append(OHLCVBar(
                    exchange=exchange,
                    trading_date=observed.date(),
                    open=open_,
                    high=high,
                    low=low,
                    close=close,
                    volume=volume,
                    source=SOURCE,
                    retrieved_at=retrieved,
                    isin=instrument["isin"],
                    symbol=instrument["symbol"],
                    security_code=instrument["security_code"],
                    series=instrument["series"],
                    adjustment_status="UNKNOWN",
                    interval=interval,
                    status=DataStatus.SECONDARY,
                ))
        return bars

    def fetch_intraday(
        self, *, exchange: str, symbol: str, day: dt.date, interval: str = "5m"
    ) -> list[OHLCVBar]:
        if interval.lower() == "1d":
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: intraday interval required"
            )
        return self.fetch_ohlcv(
            exchange=exchange, start=day, end=day, symbol=symbol, interval=interval
        )

    def fetch_quotes(self, *, exchange: str, symbols: list[str]) -> list[Quote]:
        exchange = exchange.upper()
        if exchange not in EXCHANGE_SEGMENTS:
            raise ProviderUnavailable(
                f"Angel One SmartAPI UNAVAILABLE: unsupported exchange {exchange}"
            )
        if len(symbols) > 50:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: quote batch exceeds 50 symbols"
            )
        if not symbols:
            return []
        instruments = [self._instrument(exchange, symbol) for symbol in symbols]
        tokens = [row["security_code"] for row in instruments]
        payload = self._request("POST", QUOTE_URL, json_body={
            "mode": "FULL",
            "exchangeTokens": {exchange: tokens},
        })
        data = payload.get("data") if isinstance(payload, dict) else None
        fetched = data.get("fetched") if isinstance(data, dict) else None
        unfetched = data.get("unfetched", []) if isinstance(data, dict) else []
        if unfetched:
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: provider returned unfetched symbols"
            )
        if not isinstance(fetched, list):
            raise ProviderUnavailable(
                "Angel One SmartAPI UNAVAILABLE: malformed quote response"
            )
        by_token = {str(item.get("symbolToken", "")): item for item in fetched
                    if isinstance(item, dict)}
        quotes = []
        for instrument in instruments:
            item = by_token.get(instrument["security_code"])
            if item is None:
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: requested quote missing"
                )
            observed_value = item.get("exchFeedTime") or item.get("exchTradeTime")
            observed = self._parse_timestamp(observed_value)
            price = self._number(item.get("ltp"), "last traded price")
            if price <= 0:
                raise ProviderUnavailable(
                    "Angel One SmartAPI UNAVAILABLE: invalid last traded price"
                )
            quotes.append(Quote(
                exchange=exchange,
                symbol=instrument["symbol"],
                last_price=price,
                observed_at=observed,
                source=SOURCE,
                retrieved_at=self._now(),
                isin=instrument["isin"],
                security_code=instrument["security_code"],
                status=DataStatus.SECONDARY,
                delay_seconds=None,
            ))
        return quotes

    def capabilities(self) -> list[ProviderCapability]:
        detail = "Angel One SmartAPI read-only REST market-data endpoint"
        return [
            ProviderCapability(self.name, "fetch_ohlcv", True, detail, source=SOURCE),
            ProviderCapability(self.name, "fetch_quotes", True, detail, source=SOURCE),
            ProviderCapability(self.name, "fetch_intraday", True, detail, source=SOURCE),
            ProviderCapability(self.name, "fetch_instruments", True,
                               "public Angel One scrip master", source=SOURCE),
            ProviderCapability(self.name, "stream_quotes", False,
                               "WebSocket streaming is not implemented in P1",
                               source=SOURCE),
            ProviderCapability(self.name, "adjusted_history", False,
                               "adjustment methodology is not validated in P1",
                               source=SOURCE),
        ]
