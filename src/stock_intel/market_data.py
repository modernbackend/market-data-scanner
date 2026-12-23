"""Provider-neutral market-data architecture (V2 Phase 2).

Broker preference is DEFERRED (see docs/adr-broker-selection-deferred.md).
This module defines interfaces and canonical records only for brokers:
no broker is connected, no credentials are requested or stored, there are
no order endpoints anywhere in this system, and the mock broker provider
is explicitly disconnected. Exchange-file and CSV ingestion work fully
without any broker account.

Every observation carries provenance: source, exchange, ISIN identity,
observation/trading timestamps, retrieval timestamp, quality status and
ingestion run id. Delayed and live prices are never blended silently —
each record keeps its own timestamp and source.
"""
from __future__ import annotations

import abc
import dataclasses
import datetime as _dt
import enum
import hashlib
import json


class DataStatus(str, enum.Enum):
    VERIFIED = "VERIFIED"          # official source, passed validation
    SECONDARY = "SECONDARY"        # trusted third party / derived
    UNVERIFIED = "UNVERIFIED"      # incomplete or unvalidated
    STALE = "STALE"                # outside freshness window
    UNAVAILABLE = "UNAVAILABLE"    # source cannot be accessed
    DISCREPANCY = "DISCREPANCY"    # sources disagree materially


class ProviderUnavailable(RuntimeError):
    """Raised by disconnected/blocked providers. Never silently swallowed
    into fabricated data; callers log it and mark data UNAVAILABLE."""


@dataclasses.dataclass(frozen=True)
class OHLCVBar:
    """Canonical daily/intraday bar. ISIN is identity; symbol is attribute."""
    exchange: str                  # NSE | BSE
    trading_date: _dt.date
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str
    retrieved_at: _dt.datetime
    isin: str = ""
    symbol: str = ""
    security_code: str = ""        # BSE scrip code / exchange instrument id
    series: str = ""
    turnover: float | None = None
    delivery_qty: float | None = None
    delivery_pct: float | None = None
    adjusted_close: float | None = None
    adjustment_status: str = "UNADJUSTED"   # UNADJUSTED|ADJUSTED|UNKNOWN
    interval: str = "1d"
    status: DataStatus = DataStatus.UNVERIFIED
    run_id: str = ""
    flags: tuple[str, ...] = ()

    @property
    def identity_key(self) -> str:
        """ISIN when available; otherwise exchange+code/symbol, flagged."""
        if self.isin:
            return f"ISIN:{self.isin}"
        return f"{self.exchange}:{self.security_code or self.symbol}"

    @property
    def tradable_identity(self) -> bool:
        return bool(self.isin) and "missing_isin" not in self.flags

    def content_hash(self) -> str:
        payload = dataclasses.asdict(self)
        payload["trading_date"] = self.trading_date.isoformat()
        payload["retrieved_at"] = ""      # identity ignores retrieval time
        payload["run_id"] = ""
        payload["status"] = self.status.value
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()


@dataclasses.dataclass(frozen=True)
class Quote:
    exchange: str
    symbol: str
    last_price: float
    observed_at: _dt.datetime      # exchange/source timestamp, never faked
    source: str
    retrieved_at: _dt.datetime
    isin: str = ""
    security_code: str = ""
    status: DataStatus = DataStatus.UNVERIFIED
    delay_seconds: float | None = None   # None = delay unknown, say so
    run_id: str = ""
    market_closed: bool = False          # provider session flag; False when unknown/default


@dataclasses.dataclass(frozen=True)
class CorporateAction:
    exchange: str
    action_type: str               # DIVIDEND|SPLIT|BONUS|RIGHTS|...
    source: str
    retrieved_at: _dt.datetime
    isin: str = ""
    symbol: str = ""
    security_code: str = ""
    ex_date: _dt.date | None = None
    record_date: _dt.date | None = None
    ratio_or_amount: float | None = None
    description: str = ""
    status: DataStatus = DataStatus.UNVERIFIED
    run_id: str = ""


@dataclasses.dataclass(frozen=True)
class ProviderCapability:
    provider: str
    capability: str
    supported: bool | None         # None = unknown / not verified
    detail: str = ""
    verified_on: _dt.date | None = None
    source: str = ""


def freshness_status(observed_at: _dt.datetime, now: _dt.datetime,
                     max_age: _dt.timedelta,
                     base: DataStatus = DataStatus.VERIFIED) -> DataStatus:
    """STALE when older than the window; otherwise the base status.
    A DISCREPANCY/UNAVAILABLE observation is never upgraded by freshness."""
    if base in (DataStatus.DISCREPANCY, DataStatus.UNAVAILABLE):
        return base
    if now - observed_at > max_age:
        return DataStatus.STALE
    return base


# --- Interfaces --------------------------------------------------------------

class MarketDataProvider(abc.ABC):
    """Any source of market data. Implementations must report provenance
    and timestamps on every record and raise ProviderUnavailable rather
    than invent data when the source cannot be reached."""
    name: str = "abstract"
    kind: str = "abstract"         # exchange | broker | csv | mock

    @abc.abstractmethod
    def fetch_ohlcv(self, *, exchange: str, start: _dt.date, end: _dt.date,
                    isin: str = "", symbol: str = "",
                    interval: str = "1d") -> list[OHLCVBar]:
        ...

    @abc.abstractmethod
    def fetch_quotes(self, *, exchange: str,
                     symbols: list[str]) -> list[Quote]:
        ...

    @abc.abstractmethod
    def fetch_intraday(self, *, exchange: str, symbol: str,
                       day: _dt.date, interval: str = "5m") -> list[OHLCVBar]:
        ...

    @abc.abstractmethod
    def fetch_instruments(self, *, exchange: str) -> list[dict]:
        ...

    def capabilities(self) -> list[ProviderCapability]:
        return []


class ExchangeDataProvider(MarketDataProvider):
    """Official exchange files (bhavcopy EOD, security master, corporate
    actions, delivery statistics, index EOD). File-based ingestion is
    first-class: a manually downloaded official CSV is a valid input."""
    kind = "exchange"

    @abc.abstractmethod
    def ingest_eod_file(self, path, *, source_url: str = "",
                        retrieved_at: _dt.datetime | None = None) -> dict:
        """Parse + normalise one official EOD file. Returns run summary."""

    @abc.abstractmethod
    def fetch_eod(self, day: _dt.date, *, raw_dir) -> dict:
        """Polite single fetch of the official public EOD file for a day.
        On 403/429: stop, log, raise ProviderUnavailable. No retries
        against a blocking provider, no undocumented endpoints."""


class BrokerDataProvider(MarketDataProvider):
    """INTERFACE ONLY in Phase 2. Broker selection is deferred; no live
    authentication, WebSocket or REST implementation exists. A future
    adapter (Upstox/Kite/FYERS) implements this surface so analytics
    never change when the provider does. Data-only: order placement is
    out of scope permanently (ADR-004)."""
    kind = "broker"
    connected: bool = False

    @abc.abstractmethod
    def authenticate(self, credential_ref: str) -> None:
        """Future: resolve credentials from the secure vault by reference.
        Raw secrets never pass through code, logs or git."""

    @abc.abstractmethod
    def stream_quotes(self, *, exchange: str, symbols: list[str]):
        """Future: WebSocket quote stream yielding Quote records."""

    @abc.abstractmethod
    def disconnect(self) -> None:
        ...


class DisconnectedBrokerProvider(BrokerDataProvider):
    """The Phase 2 broker placeholder: explicitly BLOCKED/disconnected.
    Every data call raises ProviderUnavailable; nothing is fabricated."""
    name = "broker-deferred"
    connected = False

    def _blocked(self):
        raise ProviderUnavailable(
            "broker selection deferred (Phase 2): no broker connected, "
            "no credentials requested; use exchange-file/CSV ingestion")

    def authenticate(self, credential_ref: str) -> None:
        self._blocked()

    def stream_quotes(self, *, exchange: str, symbols: list[str]):
        self._blocked()

    def disconnect(self) -> None:
        return None

    def fetch_ohlcv(self, **kw) -> list[OHLCVBar]:
        self._blocked()

    def fetch_quotes(self, **kw) -> list[Quote]:
        self._blocked()

    def fetch_intraday(self, **kw) -> list[OHLCVBar]:
        self._blocked()

    def fetch_instruments(self, **kw) -> list[dict]:
        self._blocked()

    def capabilities(self) -> list[ProviderCapability]:
        return [ProviderCapability(
            provider=self.name, capability="live_broker_feed",
            supported=False,
            detail="BLOCKED: broker preference deferred 21 Dec 2026; "
                   "interface + mocks only, not implemented/integrated")]


class MockBrokerProvider(BrokerDataProvider):
    """In-memory mock for adapter contract tests. Synthetic data only,
    clearly sourced as 'mock-synthetic'; never a real feed."""
    name = "mock-broker"
    connected = False              # a mock is not a connection

    def __init__(self, bars: list[OHLCVBar] | None = None,
                 quotes: list[Quote] | None = None):
        self._bars = bars or []
        self._quotes = quotes or []
        self.authenticated_ref: str | None = None

    def authenticate(self, credential_ref: str) -> None:
        # Stores only the reference label; tests must never pass secrets.
        self.authenticated_ref = credential_ref

    def stream_quotes(self, *, exchange: str, symbols: list[str]):
        for q in self._quotes:
            if q.exchange == exchange and q.symbol in symbols:
                yield q

    def disconnect(self) -> None:
        self.authenticated_ref = None

    def fetch_ohlcv(self, *, exchange, start, end, isin="", symbol="",
                    interval="1d") -> list[OHLCVBar]:
        return [b for b in self._bars
                if b.exchange == exchange and start <= b.trading_date <= end
                and (not isin or b.isin == isin)
                and (not symbol or b.symbol == symbol)
                and b.interval == interval]

    def fetch_quotes(self, *, exchange, symbols) -> list[Quote]:
        return [q for q in self._quotes
                if q.exchange == exchange and q.symbol in symbols]

    def fetch_intraday(self, *, exchange, symbol, day,
                       interval="5m") -> list[OHLCVBar]:
        return [b for b in self._bars if b.exchange == exchange
                and b.symbol == symbol and b.trading_date == day
                and b.interval == interval]

    def fetch_instruments(self, *, exchange) -> list[dict]:
        seen = {}
        for b in self._bars:
            if b.exchange == exchange:
                seen[b.identity_key] = {"exchange": exchange,
                                        "symbol": b.symbol, "isin": b.isin,
                                        "security_code": b.security_code}
        return list(seen.values())
