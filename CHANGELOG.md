# Changelog — Meta Muse NSE/BSE Market Intelligence

All entries: research/signals only, manual execution, no order placement.
V1 production behaviour (scanners, ranking, risk 0.75%/max 5, Sections
A–H, schedules) is preserved unless an entry explicitly says otherwise.
Universe architecture and R:R gate corrected/decided 21 Dec 2026 (below).

## Phase A — yfinance tier-3 provider + calendar + benchmark RS (22 Dec 2026)
- YFinanceProvider (unofficial delayed, opt-in off by default): dynamic
  .NS/.BO mapping, adjclose-ratio adjusted OHLC, SQLite cache,
  throttle/backoff, 403/429 hard stop, failure = raise + warning, no
  silent fallback; quality drops counted; discrepancy vs stored EOD
  flagged above data_quality.yfinance_discrepancy_pct (1.0%).
- NSE calendar from sourced official 2026 holiday file
  (config/nse_holidays.json); ^NSEI benchmark label wired into
  regime/RS and CLI snapshots/ranking coverage. Docs:
  docs/phaseA-yfinance.md; report: docs/reports/phaseA-report.md.

## Phase 3 — proof + BSE EOD refresh (22 Dec 2026)
- Same-code swing backtest net of itemised delivery charges/slippage,
  train/untouched-test split: negative both periods (97 trades,
  PF 0.64, -15.9% on capital) — no profitability claimed.
- Paper-trade log automatic + idempotent, partial exits, net P&L.
- Daily BSE EOD refresh script/CLI; bars brought current to
  2026-12-21. Report: docs/reports/phase3-proof-report.md.

## Phase 2 — end-to-end repo run (22 Dec 2026)
- Code-calculated swing levels (approved rules, config-driven);
  cli report runs without levels file. Chartink parser fixed to real
  page format (atlas_query + /screener/process; was parsing 0).
  predictions.csv robust loader (legacy mapped, malformed quarantined
  with count). STALE DATA WARNING when data older than threshold.
  Report: docs/reports/phase2-report.md.

## Phase 1 safety fixes (21 Dec 2026)
- Signal geometry validated (long stop<entry<T1<=T2; short mirror);
  missing/NaN levels rejected, R:R override cannot bypass.
- Portfolio caps enforced incl. existing positions: max 5, total value
  <= capital, total open risk <= max_total_open_risk_pct (3.75 default).
- CLI report supplies real snapshots (scanner/levels/EOD store);
  fundamentals/news UNAVAILABLE, scores renormalised over covered
  weights with coverage shown; coverage <60% cannot be BUY/SELL.
  Report: docs/reports/phase1-safety-report.md. Tests 99/99.

## R:R gate decision — T1 1.5R + T2 2R (21 Dec 2026)
- Resolves the 1.5R-vs-2R conflict: signal gate passes iff Target 1
  >= 1.5R AND Target 2 >= 2.0R (partial booking at T1, trail to T2);
  config `risk.target1_min_r`/`target2_min_r` replaces `min_risk_reward`.
  Section G shows T1 R / T2 R. Risk 0.75%/max 5 unchanged.

## Universe-gate correction — broad discovery, NIFTY 200 overlay (21 Dec 2026)
- `filters.py` no longer marks outside-NIFTY-200 stocks non-tradable.
  Discovery is broad across eligible NSE/BSE equities; uniform
  liquidity/price/history/suspension/data-quality gates apply to all.
  NIFTY 200 = overlay attribute/metrics (`in_nifty200`,
  `overlay_metrics`), zero ranking bonus. F&O eligibility separate
  (`fno_required` default false). Missing/unverified/stale overlay
  data => overlay UNAVAILABLE, membership unused (fail-safe, not
  fail-open). Report: `docs/reports/universe-gate-correction-report.md`.

## Dynamic-universe governance — no hardcoded symbols (21 Dec 2026)
- SUPERSEDES monitoring coverage: no permanent/favourite/pinned symbol
  list anywhere in production logic/config/prompts/reports.
  `config/monitoring_coverage.yaml` deleted; `config/monitoring.yaml`
  holds dynamic monitoring limits/rules only. Candidates only from
  dynamic sources (scanner consensus, instrument master, approved
  providers); monitoring generated from candidates + open paper
  positions + authorised events. Report Section E is now candidate
  universe/exclusions/data quality; NO QUALIFYING SETUP when none.
  Sample pipeline derives symbols/verdict from sample data at runtime.
  Audit: `docs/reports/hardcoded-symbol-audit.md`; tests
  `tests/test_dynamic_universe_governance.py` 10/10. V1 risk/2R gate/
  scanners/schedules preserved; Phase 3.1 remains shadow-only.

## Watchlist governance fix (superseded, historical) — monitoring vs discovery separation (21 Dec 2026)
- Monitoring coverage moved to `config/monitoring_coverage.yaml`
  (reporting/monitoring only, no preference); legacy
  `permanent_watchlist` / intraday `watchlist.permanent` keys deprecated
  but still read as fallback. Discovery/ranking/consensus/signals/sizing/
  backtests never read the monitoring list (regression-tested).
- Signal generation from a levels file now covers the candidate universe
  (ranked tradable discoveries, rank order) instead of only the monitored
  symbols; extended-move flag is data-driven, not a hardcoded symbol.
- Report Section E renamed Monitoring Coverage, separate from
  discoveries/opportunities; absent monitored symbols show
  NO SETUP / DATA UNAVAILABLE. Intraday tracking caps separated
  (25 candidates + monitored in addition) so monitored symbols cannot
  displace consensus names. Schedules, risk and universe unchanged.
  RCA: `docs/reports/watchlist-governance-rca.md`.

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
