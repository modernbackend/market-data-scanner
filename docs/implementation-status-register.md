# Implementation status register — NSE/BSE Market Intelligence

> **Canonical current-state register.** Use this file as the single source of truth for implementation, integration and verification status. Durable decisions live in [`docs/adr/`](adr/README.md); dated evidence lives in [`docs/history/`](history/README.md). Historical reports do not override this register or accepted ADRs.

Updated: 24 Dec 2026 (current implementation status; canonical status source).
implemented because its config/interface exists. Statuses:
SPECIFIED → SCAFFOLDED → IMPLEMENTED → TESTED → INTEGRATED →
PRODUCTION VERIFIED. "Integrated" = wired into a live schedule/report;
"production verified" = shadow-validated + the user-approved cutover.

| Module | Status | Evidence / notes |
|---|---|---|
| Scanner ingestion (Chartink CSV/paste) | TESTED | V1 `ingest.py`; sample pipeline test. Live via 08:30 report research step. |
| Scanner consensus / category breadth | TESTED | V1 `aggregate.py`; 20 active scanners, SC02 disabled, SC04 reserve, SC20 @0.25. |
| Broad discovery + uniform eligibility gates; NIFTY 200 overlay only | TESTED, merged PR #2 (main 2e251f6) | `filters.py`; membership never gates tradability or ranking; overlay metrics separate; F&O separate. |
| Technical indicators (EMA/RSI/MACD/VWAP/ATR/pivots/RS) | TESTED | V1 `indicators.py`. |
| Ranking (single score, coverage disclosure) | TESTED | V1 `ranking.py`. Weights frozen at baseline; V2 swing/intraday split is SPECIFIED only. |
| Conditional signals + R:R/extension gates | TESTED | V1 `signals.py`. DECIDED 21 Dec 2026: T1 minimum 1.5R and T2 minimum 2.0R; see [`ADR-004`](adr/ADR-004-risk-reward-gate.md). |
| Position sizing (0.5–1% risk) | TESTED | V1 `risk.py`; V1 defaults 0.75%/5 positions unchanged. |
| Sections A–H report generator (V1 mapping) | TESTED | V1 `report.py`; V2 section redefinition SPECIFIED, not adopted. |
| Prediction-vs-actual tracking | IMPLEMENTED | V1 `tracking.py`; 30/60/90-day reviews defined, no matured history yet. |
| Cost-aware backtester | TESTED | V1 `backtest.py`; no-lookahead tested. SC01/SC08 paper-trade candidates only. |
| Paper-trade log accounting | IMPLEMENTED (legacy lifecycle) / PENDING_TRIGGER FIX IN REVIEW | `tracking.py` records candidate setups and net-of-charge exits; existing append path incorrectly marks conditional setups `open` before entry confirmation. PR #20 adds failing-first lifecycle regression tests; implementation is now pushed on PR #20; Muse failing-first verification completed 25 Dec 2026 (3 passed, 4 expected failures), with final implementation verification and Claude review pending. Do not count pending setups as open/performance. |
| SQLite/CSV storage (V1 tables) | IMPLEMENTED | V1 `storage.py`. |
| Schedules (08:30 pre-market, intraday monitor, EOD refresh) | DOCUMENTED / EXTERNAL | Repository YAML is declarative only; external orchestrator owns execution. Intraday remains disabled until D0 plus completed-bar producer and runner are available. |
| **Instrument master (ISIN canonical, NSE+BSE merge, eligibility, effective-date history)** | **TESTED** | **Phase 1: `instruments.py` + `tests/test_instruments.py`. NOT integrated into live reports/universe (pending conflict #2 decision + shadow mode).** |
| Broad discovery universe (all NSE/BSE) | IMPLEMENTED (data layer) | Discovery/tradable flags exist in instrument master; live reports still NIFTY 200. |
| Broker data adapter (Upstox/Kite/FYERS) | **BLOCKED** (interface SCAFFOLDED) | Phase 2: `BrokerDataProvider` interface + disconnected/mock providers, mock-tested. Selection deferred by the user 21 Dec 2026; no connection/credentials. See `docs/adr/ADR-002-broker-selection-deferred.md` and `docs/broker-capability-matrix.md`. |
| Provider-neutral data interfaces + provenance/status model | **TESTED** | Phase 2: `market_data.py` (Market/Exchange/Broker providers, OHLCV/Quote/CorporateAction, VERIFIED…DISCREPANCY). |
| Exchange EOD ingestion (BSE UDiFF) | **TESTED** | Phase 2: `eod.py`+`market_store.py`; real official BSE file 18 Dec 2026 ingested (5,126 bars, 0 quarantined, raw retained, idempotent). NOT integrated into live reports. |
| Exchange EOD ingestion (NSE bhavcopy) | **IMPLEMENTED, fetch BLOCKED** | Parser (UDiFF+legacy) fixture-tested; official fetch HTTP 403 20 Dec 2026, provider stopped, MANUAL_REQUIRED manual-file path. |
| Data-quality + reconciliation engine | **TESTED** | Quarantine, duplicates, missing-bar calendar, staleness, cross-exchange discrepancy (material flag). |
| Market-data SQLite schema (7 tables) | **TESTED** | source_observations/ohlcv_bars/corporate_actions/data_ingestion_runs/data_quality_events/exchange_files/provider_capabilities. No Postgres/Redis/Parquet. |
| Corporate actions / delivery ingestion | IMPLEMENTED (parser) | Fixture-tested; no real file ingested yet; bars stay UNADJUSTED, no silent adjustment. Delivery columns parsed when present. |
| Index/sector EOD history | **BLOCKED / UNAVAILABLE** | NSE `ind_close_all` fetch HTTP 403 on 21 Dec 2026 (single polite check, provider stopped). Manual files or broker history required. |
| BSE EOD history backfill | **TESTED (shadow data layer)** | Phase 3 official UDiFF backfill; exact coverage in `docs/history/phase3-historical-data-backfill.md`. |
| Unified analytics snapshot + shadow report | **TESTED (shadow)** | `analytics/snapshot.py`, `reports/phase3/daily-market-intelligence.md`, analytics SQLite tables. SHADOW_ONLY. |
| Market-regime engine (code) | **TESTED (shadow)** | Phase 3 `analytics/regime.py`: composite trend/breadth/momentum/volatility, derived confidence, missing/stale/contradictory handling, no-look-ahead tested. Benchmark = labelled BSE equal-weight proxy (no index history). NOT integrated live. |
| Sector rotation scoring | **TESTED (fixtures); real output UNAVAILABLE** | Phase 3 `analytics/sector_rotation.py` weighted scoring/classification fixture-tested; no sector index/membership history ingested (NSE index files HTTP 403), rankings never fabricated. |
| Relative-strength engine (multi-horizon) | **TESTED (shadow)** | Phase 3 `analytics/relative_strength.py`: RS pp vs labelled proxy, acceleration, EMA trend, 52w-high distance, liquidity gate, leader classes. Unadjusted prices. No BUY from RS alone. |
| Smart-money / delivery engine | SPECIFIED | Phase 3+; needs reliable delivery data first. |
| News/catalyst engine | SPECIFIED | Research step today; no dedup/classifier code. |
| Early-trend discovery (EARLY WATCH etc.) | SPECIFIED | Phase 4+; RS emerging-leader class is a partial precursor only. |
| Strategy lab (ORB variants, momentum, pullback, VCP, VWAP, sector leader) | SCAFFOLDED | Starter ORB placeholder; SC01/SC08 evidence in scanner config. Phase 4. |
| Backtest governance (walk-forward, PIT, rejected register) | SPECIFIED | Phase 5; 5 EMA Short rejected, recorded in audit/memory. |
| Unified swing/intraday scores | SPECIFIED | Phase 6; must calibrate on outcomes. |
| Portfolio-level risk engine | SPECIFIED | Phase 6. |
| ML research layer | SPECIFIED | Phase 7; premature without outcome history. |
| PostgreSQL/Parquet store | NOT IMPLEMENTED | No PostgreSQL/Parquet schema or adapter is implemented; SQLite is the current store. |
| EOD / weekly / monthly reports | SPECIFIED | Phase 7; no new schedules without approval. |
| Order placement | — | **Never.** Signals only, manual execution (ADR-004). |

## Phase log
- 20 Dec 2026: V2 audit delivered; the user approved Phase 0 + 1.
- Phase 0: initial V1 repository baseline and creation of this register.
- Phase 1: instrument master implemented + tested; not integrated live.
- 21 Dec 2026: Phase 2 (broker-independent) implemented + tested;
  broker selection deferred (BLOCKED), NSE fetch 403/MANUAL_REQUIRED,
  BSE real EOD seed ingested. Live behaviour/schedules unchanged.
- 21 Dec 2026: Phase 3 shadow analytics (regime/sector/RS + unified
  snapshot), BSE history backfill, BSE listings merged into master.
  Sector real output UNAVAILABLE (no index history); benchmark is a
  labelled BSE equal-weight proxy. Live behaviour/schedules unchanged.

## Phase 3.1 additions (21 Dec 2026)
| Component | Status | Evidence |
|---|---|---|
| Data reconciliation | TESTED | phase3.1-data-reconciliation.md, SQL reproduced |
| Corporate-action framework + discontinuity detector | TESTED | test_phase31_modules, test_phase31_ca_discontinuities 5/5; CA data UNAVAILABLE |
| Benchmark validation | TESTED (proxy) / BLOCKED (official) | phase3.1-benchmark-validation.md |
| RS calibration v2.0-candidate | TESTED, shadow-parallel; v1.0 default | test_phase31_rs 9/9 |
| Leader classification v2.0-candidate | TESTED, candidate only | phase3.1-leader-validation.md |
| Sector rotation real output | UNAVAILABLE | phase3.1-sector-readiness.md |
| Scanner/entry/exit/Time Machine/risk/sizer | IMPLEMENTED+TESTED, SHADOW | test_phase31_modules 15/15 |
| News/alerts/fundamentals | IMPLEMENTED+TESTED (thin, filings-first) | test_phase31_modules |
| Day Trader broker/Pelosi | EXCLUDED/DEFERRED | assessment doc |
| Broker integration | BLOCKED/DEFERRED | ADR |
| Watchlist governance fix | SUPERSEDED, historical (3ff0516) | Replaced by dynamic-universe governance; retained as history. |
| Dynamic-universe governance (no hardcoded symbols) | TESTED, merged PR #2 (main 2e251f6) | test_dynamic_universe_governance 21/21; supersedes monitoring coverage; Section E warnings; audit PASS |


## 24 Dec 2026 status refresh
- PR #19 (NSE MCP Accept header + synthetic session fixture correction) merged to main; main includes the merged fix. Live NSE PASS is an owner/Muse-reported observation, not a claim of independent verification in this register.
- Paper-log trigger lifecycle is under a separate failing-first change (PR #20): conditional setups must remain `pending_trigger` until a later qualifying long-side market observation confirms `high/last >= entry trigger` within five trading sessions. Untriggered setups expire at the end of session five. Entry provenance is recorded; the 15-session time-stop begins only after confirmed entry. Pre-entry exits are refused. Muse's failing-first verification completed 25 Dec 2026 (3 passed, 4 expected failures); Muse verification of the implementation head and Claude review remain pending.
- This register refresh is documentation-only; it does not implement or change runtime behaviour.
