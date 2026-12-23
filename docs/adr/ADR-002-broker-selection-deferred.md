# ADR: Broker selection deferred (Phase 2, 21 Dec 2026)

**Decision:** Build the provider-neutral data foundation and official
exchange EOD ingestion now; defer broker selection. No broker
connection, credentials, account, subscription or live feed in Phase 2.

**Why:** (1) Exchange EOD + CSV ingestion covers daily research,
backtesting inputs and reconciliation without cost or credentials.
(2) Broker choice depends on the user's existing accounts and the five
open conflicts (esp. intraday scope/cap), which are his decisions.
(3) Interfaces + mocks (`market_data.BrokerDataProvider`,
`DisconnectedBrokerProvider`, `MockBrokerProvider`) keep the future
adapter a contained addition; analytics never depend on a vendor.
(4) Pricing/limits verified at audit (20 Dec 2026) may change; verify
again at selection.

**Consequences:** No live quotes/intraday candles from a broker yet;
intraday monitoring continues on existing delayed public sources with
timestamps labelled. Broker integration status = **BLOCKED**
(interface SCAFFOLDED, mock-tested), never IMPLEMENTED/INTEGRATED.
Revisit when the user selects a provider; then follow the checklist in
`../broker-capability-matrix.md`. Data-only forever: no order endpoints.
