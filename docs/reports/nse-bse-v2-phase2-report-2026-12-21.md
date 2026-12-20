# NSE/BSE Market Intelligence V2 — Phase 2 delivery report
## Data foundation & broker-neutral adapter · 21 Dec 2026 (IST)

Broker preference **DEFERRED** honoured throughout: no broker
connection, no credentials requested, no account/signup/subscription,
no order endpoints, no login automation, no new schedules.

## A. Executive summary

Phase 2 broker-independent workstream is **implemented + tested, not
live-integrated**. Provider-neutral interfaces, NSE/BSE EOD parsers
(UDiFF + legacy), ISIN normalisation, data-quality/reconciliation
engine and a 7-table SQLite market store now exist in V1's repo as
isolated new modules. Real official BSE EOD data for Fri 18 Dec 2026
was ingested (5,126 bars). NSE's official bhavcopy fetch returned
HTTP 403 on a single polite request — provider stopped, failure
logged, NSE EOD marked **MANUAL_REQUIRED** with a first-class manual
file path. Broker integration is **BLOCKED** (interface + mocks only).
V1 production behaviour, configs, ranking, risk (0.75%, max 5),
1.5R/2R conflict, Sections A–H, NIFTY 200 live universe, 25-symbol
intraday config and all schedules are unchanged — verified by
`git diff`: `config/` and all live-path modules byte-identical.

Baseline confirmed before work: commits `6319e43` (Phase 0),
`23d007a` (Phase 1), starter `ecffbc1`; tests before: V1 smoke 8/8,
instruments 10/10, starter 7/7 PASS.

## B. Files created and modified

Created: `src/stock_intel/market_data.py`, `src/stock_intel/eod.py`,
`src/stock_intel/market_store.py`, `tests/test_phase2_data.py`,
`docs/broker-capability-matrix.md`,
`docs/adr-broker-selection-deferred.md`,
`docs/broker-adapter-design.md`, `docs/data-coverage-phase2.md`,
`data/raw/bse/2026-12-18/BhavCopy_BSE_CM_0_0_0_20261218_F_0000.CSV`
(real official file, retained raw).
Modified: `src/stock_intel/cli.py` (+`eod-ingest`, `eod-coverage`,
`eod-record-failure` subcommands only), `README.md` (+Phase 2
section), `docs/implementation-status-register.md`.
Runtime (gitignored, regenerable): `data/market/market_data.db`.
**Not modified:** anything in `config/`, ranking/risk/signals/report/
filters/aggregate/ingest/indicators/backtest/tracking/storage/config
modules, any cron/schedule.

## C. Architecture implemented

- `market_data.py`: `MarketDataProvider`, `ExchangeDataProvider`,
  `BrokerDataProvider` (interface only), `DisconnectedBrokerProvider`
  (every call raises `ProviderUnavailable`), `MockBrokerProvider`
  (synthetic, source-labelled, `connected=False`),
  `CsvMarketDataProvider` (in `eod.py`, works with zero credentials).
  Canonical `OHLCVBar`/`Quote`/`CorporateAction`/`ProviderCapability`
  with provenance: source, exchange, ISIN identity, trading +
  retrieval timestamps, status
  (VERIFIED/SECONDARY/UNVERIFIED/STALE/UNAVAILABLE/DISCREPANCY),
  run id, flags. Freshness helper never upgrades DISCREPANCY/
  UNAVAILABLE; delayed vs live never blended (per-record timestamps).
- `eod.py`: UDiFF + legacy NSE + legacy BSE + generic CSV parsers;
  delivery qty/% when present; corporate-action parser (adjustment
  recorded, bars stay `UNADJUSTED`, never silently adjusted);
  validation/quarantine (invalid OHLC, non-positive prices, negative
  volume/turnover, delivery inconsistencies, duplicates, missing
  fields); missing-bar detection vs weekday+holiday calendar;
  cross-exchange reconciliation by ISIN+date with materiality flag;
  master matching by ISIN only (symbol alone never merges;
  missing-ISIN bars flagged, UNVERIFIED, non-tradable identity).
  Series/group flags (BE/BZ, BSE T/XT/Z/M/MT…) ride on bars;
  eligibility remains Phase 1's gates.
- `market_store.py`: SQLite tables `source_observations`,
  `ohlcv_bars`, `corporate_actions`, `data_ingestion_runs`,
  `data_quality_events`, `exchange_files`, `provider_capabilities`.
  Idempotent upserts; same-key/different-content = conflict (original
  retained, event logged, incoming kept as observation); raw files
  copied once by hash, never overwritten (hash-suffix on name clash);
  failed/blocked runs logged; point-in-time `bars_asof` (trading date
  AND retrieval date ≤ as-of — no look-ahead). No PostgreSQL/Redis;
  Parquet not justified at ~5k bars/day.

## D. NSE/BSE source availability

- **BSE — real data obtained.** One polite fetch of the official
  public UDiFF file
  `https://www.bseindia.com/download/BhavCopy/Equity/BhavCopy_BSE_CM_0_0_0_20261218_F_0000.CSV`
  → HTTP 200, 875,980 bytes, sha256 `2476d9ee…c377`, retrieved
  2026-12-20T18:57:44Z, raw retained under `data/raw/bse/2026-12-18/`.
- **NSE — BLOCKED / MANUAL_REQUIRED.** One polite fetch of
  `https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20261218_F_0000.csv.zip`
  → **HTTP 403 Forbidden**. Provider stopped immediately; no retry,
  no evasion, no undocumented endpoints. BLOCKED run + quality event
  logged in the market DB. NSE parser is implemented and
  fixture-tested (UDiFF + legacy incl. delivery columns); manual
  path: download bhavcopy CSV/ZIP from nseindia.com →
  `eod-ingest --exchange NSE --file <file>`.
- Corporate actions, index/sector EOD, delivery (MTO): parsers/
  storage ready where applicable; **no real file ingested yet** —
  marked UNAVAILABLE/MANUAL_REQUIRED, not manufactured.

## E. Data coverage and freshness

Verified coverage (actually stored bars only; full matrix in
`docs/data-coverage-phase2.md`):

| Dataset | Exchange | From | Latest | Quality |
|---|---|---|---|---|
| Equity EOD OHLCV | BSE | 2026-12-18 | 2026-12-18 | VERIFIED, 5,126 bars/instruments, 1 trading day |
| Equity EOD OHLCV | NSE | — | — | UNAVAILABLE / MANUAL_REQUIRED (403) |
| Instrument master | NSE | 2026-12-20 | 2026-12-20 | VERIFIED (Phase 1, 2,658) |
| Index/sector EOD, corp actions, delivery | NSE/BSE | — | — | UNAVAILABLE (not ingested) |
| Intraday/live quotes | NSE/BSE | — | — | BLOCKED (broker deferred) |

BSE seed detail: rows seen 5,126 → bars stored **5,126**, quarantined
**0**, missing ISIN **0**, duplicates/conflicts **0**; re-ingest
inserted **0** (5,126 duplicates, raw already retained — idempotent).
Series mix: B 1,878 · X 1,111 · A 705 · F 447 · M 319 · XT 246 ·
T 152 · MT 82 · Z 64 · G 48 · E 40 · IF 18 · P 8 · MS 4 · R 3 · TS 1
(includes SME/T2T/debt/ETF groups — discovery data, eligibility
gates decide tradability). ISIN match vs Phase 1 NSE master:
**2,473 matched** (dual-listed evidence), **2,653 unmatched**
(BSE-only equities + X/F/M/XT/G/E/IF etc. series not in the NSE
main-board master). Watchlist on BSE 18 Dec: BANKBARODA ₹303.30,
KALYANKJIL ₹725.95, GROWW ₹246.15, MEESHO ₹269.75 (BSE-the-stock is
NSE-listed, correctly absent). Freshness: EOD as of 18 Dec close,
retrieved 20 Dec — labelled, never presented as live.

## F. Data-quality test results

`tests/test_phase2_data.py` — **11/11 PASS** (synthetic fixtures,
clearly labelled; no pytest needed): UDiFF BSE parse + quarantine
(duplicate/invalid-high/non-positive) + missing-ISIN non-tradable;
legacy NSE/BSE formats + delivery; idempotent ingest + raw retention
+ never-overwrite + conflict handling + failed/BLOCKED run logging;
dual-listing reconciliation discrepancy (material, >1% tolerance) +
ISIN-only master matching; missing-bar calendar (holiday/weekend) +
staleness (DISCREPANCY never upgraded); corporate actions idempotent
+ no silent adjustment; point-in-time no-look-ahead; CSV provider
without broker; broker disconnected (all calls raise) + mock
contract; SQLite provenance/coverage/schema; T2T series flags
preserved. Real-data quality: BSE file 0 quarantined / 0 duplicates /
0 missing ISIN (above). Cross-exchange reconciliation on real data
awaits an NSE file (manual) — fixture-proven only, stated honestly.

## G. Broker readiness assessment

Status **BLOCKED / SCAFFOLDED** — interface + mocks, never
IMPLEMENTED/INTEGRATED. Capability matrix
(`docs/broker-capability-matrix.md`, seeded into
`provider_capabilities`, verified_on 2026-12-20 from the audit —
**re-verify at selection**): Upstox V3 (₹0 API, 1-min from 2022,
5,000-instrument socket — audit's recommended candidate), Kite
Connect (₹500/mo for data, daily token), FYERS (free Standard too
small at 100 symbols; Prime ₹499/mo+GST). ADR:
`docs/adr-broker-selection-deferred.md`. Adapter design (vault-ref
auth, WebSocket staleness/reconnect, ISIN mapping, rate-limit stop
rule, no order endpoints): `docs/broker-adapter-design.md`.
System works fully on exchange-file/CSV ingestion without a broker.

## H. Regression test results

Before: V1 smoke **8/8**, instruments **10/10**, starter **7/7**.
After: V1 smoke **8/8 PASS**, instruments **10/10 PASS**, Phase 2
**11/11 PASS**, starter **7/7 PASS**. `git diff` vs Phase 1 commit:
`config/` and live-path modules unchanged (0 diff lines); schedules
untouched (no cron files read-modified, none created).

## I. Git commit hashes

- Phase 0 baseline: `6319e43729b87e0b2113abb96e402e5e5daab7d6`
- Phase 1: `23d007ac9d0281e689915454035780852c9d0d51`
- Starter baseline: `ecffbc1`
- **Phase 2: `548dd883101fa4005db7c61085a72892ab260f16`**
  (12 files, +6,746/−4; working tree clean)

## J. Outstanding issues

1. NSE EOD fetch 403 → MANUAL_REQUIRED; needs manual bhavcopy files
   (or broker history after selection) for NSE bars + real
   cross-exchange reconciliation.
2. Only one trading day of real EOD stored (BSE 18 Dec 2026);
   history backfill is per-day files, politely, stop-on-block.
3. Index/sector EOD, corporate actions, delivery (MTO): no real
   files yet. Adjusted prices await corporate-action data + tests.
4. BSE-only instruments (2,653 unmatched) not yet in the instrument
   master as listings — Phase 1 master is NSE-seeded; merging BSE
   bhavcopy listings into master history is a candidate next step.
5. Broker selection + the 5 audit conflicts remain the user's
   decisions (unchanged, not silently resolved).
6. Nothing Phase 2 feeds live reports — shadow mode + approval first.

## K. Implementation-status register

Updated `docs/implementation-status-register.md`: provider-neutral
interfaces TESTED; BSE EOD ingestion TESTED (real seed); NSE EOD
IMPLEMENTED with fetch BLOCKED/MANUAL_REQUIRED; quality/
reconciliation TESTED; market SQLite schema TESTED; corporate-action
parser IMPLEMENTED (fixture only); broker adapter **BLOCKED**
(interface SCAFFOLDED, mock-tested); index/sector EOD SPECIFIED.
Nothing marked INTEGRATED/PRODUCTION VERIFIED that isn't.

## L. Recommendation for Phase 3 / next steps

Phase 3 (regime + sector rotation + relative strength as tested code)
can proceed broker-independently, but its inputs are only as good as
history depth: recommend first (a) manual NSE bhavcopy for 18 Dec +
a short multi-day backfill (BSE official files + manual NSE files)
so regime/breadth/RS have real series, (b) merge BSE listings into
the instrument master, (c) index/sector EOD manual files. Then
Phase 3 engines in shadow mode against the research-step regime.
Broker selection remains the gate for intraday/live data only.
