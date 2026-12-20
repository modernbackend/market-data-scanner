# Changelog — Meta Muse NSE/BSE Market Intelligence

All entries: research/signals only, manual execution, no order placement.
V1 production behaviour (scanners, ranking, risk 0.75%/max 5, 1.5R vs 2R
gate, Sections A–H, NIFTY 200 live universe, 25-symbol intraday,
schedules) is preserved unless an entry explicitly says otherwise —
none does yet.

## Phase 3 — analytics engines, shadow mode (21 Dec 2026)
- BSE EOD historical backfill via official UDiFF bhavcopy files
  (polite sequential retrieval, raw files + SHA-256 retained,
  idempotent ingestion). NSE bhavcopy/index files: HTTP 403,
  MANUAL_REQUIRED/UNAVAILABLE, not bypassed.
- BSE listings merged into the ISIN instrument master (dual-listed vs
  BSE-only; SME/T2T/ETF-MF/debt/REIT-InvIT/rights classified separately).
- New `analytics/` package (SHADOW_ONLY): market regime engine
  (BULLISH/BEARISH/SIDEWAYS/HIGH_VOLATILITY_STRESS, derived confidence),
  sector rotation engine (fixture-tested; real output UNAVAILABLE until
  sector index history exists), relative-strength engine vs an
  explicitly labelled BSE equal-weight proxy benchmark, unified daily
  snapshot + `reports/phase3/daily-market-intelligence.md`.
- Analytics SQLite tables: regime/sector/RS snapshots,
  sector_constituents_history, analytics_runs, analytics_data_quality.
- Performance: batched bar storage + UDiFF fast-path parser (semantics
  unchanged, Phase 2 tests still 11/11).
- Docs: complete project report, Phase 3 delivery + backfill reports.

## Phase 2 — data foundation, broker deferred (21 Dec 2026, `548dd88`)
- Provider-neutral interfaces + provenance/status model; NSE/BSE EOD
  parsers (UDiFF + legacy); normalisation, quarantine, reconciliation;
  7-table SQLite market store; broker interface + mocks only (BLOCKED).
- Real BSE bhavcopy 18 Dec 2026 ingested (5,126 bars). NSE fetch 403.

## Phase 1 — instrument master (20 Dec 2026, `23d007a`)
- ISIN-canonical master, eligibility gates, effective-date history.
  NSE seed: 2,658 instruments, 2,090 tradable-flagged, NIFTY 200 200/200.

## Phase 0 — baselines (20 Dec 2026, `6319e43`, starter `ecffbc1`)
- Git baselines, snapshot + hashes, implementation-status register.
- V1 smoke 8/8, starter 7/7 recorded.


## Phase 3.1 — 21 Dec 2026
Data reconciliation, corporate-action/benchmark/sector validation, RS
calibration + leader validation (v2.0 candidates, defaults unchanged),
India-native Day Trader concept modules (scanner/entry/exit/Time
Machine/risk/sizer/news/alerts/fundamentals), validation report.
Watchlist governance fix in separate commit 3ff0516.
