# Broker adapter design (Phase 2 — design + mocks only, BLOCKED)

Interface: `stock_intel.market_data.BrokerDataProvider`
(extends `MarketDataProvider`). A future adapter implements:

- `authenticate(credential_ref)` — resolves the secret from the secure
  vault by reference at runtime; raw tokens never in code/logs/git.
  Token renewal (e.g. Kite daily expiry) handled inside the adapter;
  failure = `ProviderUnavailable`, logged, data marked UNAVAILABLE.
- `fetch_ohlcv / fetch_intraday / fetch_quotes / fetch_instruments` —
  return canonical `OHLCVBar`/`Quote` records with ISIN identity,
  source, observed + retrieved timestamps, delay, status, run id.
  Provider symbol/token mapping goes through the Phase 1 ISIN master;
  unmapped instruments are flagged, never guessed.
- `stream_quotes(exchange, symbols)` — WebSocket iterator of `Quote`;
  reconnect with backoff, heartbeat/staleness detection, subscription
  cap respected (see capability matrix), no silent gaps: disconnects
  emit quality events and quotes age to STALE via `freshness_status`.
- `capabilities()` — verified capability rows for
  `provider_capabilities`; `disconnect()` — clean shutdown.

Contract tests today: `MockBrokerProvider` (synthetic, source-labelled
`mock-synthetic`, `connected=False`) and `DisconnectedBrokerProvider`
(every call raises `ProviderUnavailable`) in
`tests/test_phase2_data.py`. Rate-limit rule for the real adapter:
stop the provider scope on 429/block, log, report — never evade.
**No order placement endpoints, ever** (ADR-004); data-only scopes
requested from the provider where available.
