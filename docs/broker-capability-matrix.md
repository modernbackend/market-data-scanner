# Broker capability matrix — Phase 2 (selection DEFERRED)

**Status: BLOCKED / SCAFFOLDED.** No broker is connected, no credentials
requested, no account/subscription created. Figures below are from the
V2 audit checked **20 Dec 2026** (`docs/reports/
nse-bse-v2-audit-2026-12-20.md` §5) — **re-verify against official
documentation at selection time**; pricing/limits change. Rows are also
seeded in SQLite `provider_capabilities` with `verified_on=2026-12-20`.

| Capability | Upstox API V3 | Zerodha Kite Connect | FYERS API |
|---|---|---|---|
| API charge (audit) | ₹0 trading + data APIs | Personal free (no live/historical data); Connect ₹500/mo per API key | Standard free; Prime ₹499/mo + GST |
| Historical daily | From 2000 | Several years (Connect) | 5y Standard; NSE 1998 / BSE 2019 Prime |
| Historical intraday | 1-min from Jan 2022 | Connect plan; 3 req/sec | 1y Standard; NSE 2017 / BSE 2019 Prime |
| WebSocket capacity | 2 conn (5 Plus); 5,000 LTPC / 2,000 full instruments | 3 conn × 3,000 instruments | 100 symbols Standard; 5,000 Prime |
| Market-wide monitoring fit | Strong (broad universe in LTPC) | Strong | Standard too small; Prime needed |
| REST limits (audit) | 50/sec, 500/min, 2,000/30min | Quotes 1/sec, history 3/sec, other 10/sec | Data 5/sec, 50/min, 5,000/day Std; 10/500/500k Prime |
| Instrument master | Official file, ISIN-keyed keys | Instrument tokens file | Symbol master via API |
| Quotes | REST + WebSocket | WebSocket (Connect) / quote API | Quotes API 50/req Std, 1,000 Prime |
| Token renewal | OAuth; analytics token for data | Daily expiry ~06:00 IST (auth chore) | Daily auth code → token |
| Static IP | Binds API *orders* only; data-only unaffected | Same (orders only) | Same (orders only) |
| Data retention / licensing | Personal use; commercial redistribution needs separate arrangement | Personal use terms | Personal use terms |
| Latency | Not measured (no connection) | Not measured | Not measured |

**Audit recommendation (unchanged, not a decision):** Upstox V3 first
candidate (₹0 API, deep 1-min history, broad socket). Kite if the user
already trades there and accepts ₹500/mo + daily token. FYERS only with
Prime for market-wide work.

**Selection checklist when the user decides:** re-verify pricing/limits
on official docs → confirm BSE coverage + ISIN mapping → confirm
data-retention/private-use terms → token via secure vault (reference
only in code) → implement `BrokerDataProvider` adapter → mock/contract
tests → shadow comparison vs exchange EOD → approval before any live
report uses it. Order endpoints are never implemented (ADR-004).
