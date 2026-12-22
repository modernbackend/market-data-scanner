# Phase 2 report — end-to-end repo run (22 Dec 2026)
Base: main d24b0e3 (PR #5 merged). Signals only, manual execution,
no orders/credentials/hardcoded symbols, no profitability claim.

## Failing tests first (real output)
```
ImportError: cannot import name 'swing_levels' from 'stock_intel.signals'
AttributeError: module 'stock_intel.ingest' has no attribute 'parse_chartink_process_response'
pandas.errors.ParserError: Expected 12 fields in line 3, saw 19   (predictions.csv)
```

## Implemented
5. Code-calculated swing levels (`signals.swing_levels`, config
   `swing:`): approved rules exactly (long-only, EMA20/50, RSI 50–70,
   relvol ≥1.2, trigger prior high+0.1%, zone +0.5%, no-chase 2%,
   ATR/swing-low stop, >8% reject, T1 1.5R partial 50%, T2 2.5R/swing
   high ≥2R, EMA20 invalidation, 15-session time stop, ≥60 bars).
   `cli report` without `--levels`: scanner CSV → consensus → filters
   → snapshots → ranking → swing levels → signals → portfolio caps →
   report. Swing rejections printed with reasons.
6. Chartink parser: diagnosed real format — page is JS shell, results
   via embedded `atlas_query` + POST `/screener/process` (old
   /stocks/SYM.html regex parsed 0). Parser + fetch reworked, polite
   delay, 403/429/drop stops provider. One live POST succeeded during
   diagnosis (7 rows, real close/per_chg/volume); subsequent fetches
   were connection-dropped by provider — stopped per rate-limit rules,
   CSV export remains fallback. Fixture uses real format, synthetic
   symbols.
   predictions.csv: robust loader — legacy 12-col rows mapped (91 in
   live file), malformed quarantined with count, scoring no longer
   crashes; result-without-P&L is not a closed trade.
   Stale data: STALE DATA WARNING atop report when bars/scanner data
   older than `data_quality.stale_max_age_days` (1).
   Scheduler/intraday/WhatsApp: repo-based crons already exist outside
   git (repo-premarket-report, repo-intraday-monitor); documented in
   README; no secrets in repo (none needed). Parent to add stale-warning
   wording to cron bodies if desired (exact text: "If latest bars/
   scanner data is older than data_quality.stale_max_age_days, headline
   STALE DATA WARNING and WAIT — never issue entries off stale closes.").

## Evidence
- Tests 105/105: governance 21, instruments 10, phase1 11, phase2-data
  11, phase2-end-to-end 6 (new), phase3.1 15+9+5, phase3 8, smoke 9.
- Audit PASS (0 production/scheduler equity tickers); secret scan clean.
- End-to-end sample run (Fri 18 Dec data, run date 22 Dec): 177
  symbols, 8 conditional setups, 5 BUY SETUP + caps correctly WAIT-ing
  extras (max 5), STALE warning printed (data 4 days old), swing
  rejections listed. ~46s (EOD query unindexed).

## Still unverified
- Live Chartink fetch reliability (provider dropping connections at
  test time; parser proven, fetch not production-verified).
- EOD bars stale (last bar 18 Dec; Monday bars missing — NSE EOD
  MANUAL_REQUIRED, BSE backfill not refreshed daily).
- RS component not wired in CLI (coverage cap 70%); fundamentals/news
  UNAVAILABLE; open positions manual CSV; swing rules unbacktested
  (Phase 3); profitability unproven. Phase 3 not started.
