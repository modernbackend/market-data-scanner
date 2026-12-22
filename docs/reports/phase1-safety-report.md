# Phase 1 Safety Bugs — Report (21 Dec 2026)
Expert review at 8374b74. Signals only, no orders/credentials/hardcoded
symbols, no invented data. Failing tests written first
(`tests/test_phase1_safety.py`, 11 tests), then fixed.

## Pre-fix failure evidence (real output)
```
ImportError: cannot import name 'apply_portfolio_limits' from 'stock_intel.risk'
BUG1 invalid long accepted: STRONG BUY SETUP 2.4   (entry 100, stop 105)
BUG3/4 no-snapshot score/coverage: 60.0 20  (BUY needs 65: impossible)
```

## Fixes
1. **Geometry validation** (`signals.make_signal`): long requires
   stop < entry < T1 <= T2; short T2 <= T1 < entry < stop. Missing/NaN/
   inf/non-positive rejected with ValueError before anything else; the
   R:R override cannot bypass it (tested). Direction-aware SELL SETUP.
   Behaviour change: missing T2 now raises (was WAIT) — smoke test updated.
2. **Portfolio caps** (`risk.apply_portfolio_limits`, wired into CLI
   actionable-plan selection in rank order): max 5 open positions
   counting existing (`--open-positions` CSV input; default explicit
   none, none invented), total position value <= capital, total open
   risk <= `risk.max_total_open_risk_pct` (default 3.75% = 5x0.75,
   owner-configurable). Quantity capped or zeroed with explicit note;
   zeroed setups downgrade to WAIT.
3. **Real snapshots** (`cli.build_snapshots`): scanner-results
   close/volume, levels-file fields actually present, EOD-store bars ->
   indicators.snapshot (source+last-bar date labelled). Missing fields
   stay missing. Removed invented `bars=252`. Sample run now reaches
   70% coverage / scores >65 for names with real bars; thin-data names
   stay capped and disclosed. Coverage <60% cannot become BUY/SELL.
4. **Fundamentals/news UNAVAILABLE**: components excluded, score
   renormalised over covered weights, coverage % shown, report Section D
   prints "Fundamentals: UNAVAILABLE. News: UNAVAILABLE." until a real
   source supplies them. No neutral-fill.

## Tests (real output, this session)
All 9 suites: governance 21, instruments 10, phase1-safety 11, phase2 11,
phase31-ca 5, phase31-modules 15, phase31-rs 9, phase3 8, smoke 9
= **99/99 PASS**. Hardcoded-symbol audit PASS (0 production/scheduler
equity tickers). Sample pipeline rerun OK (~17s incl. EOD snapshot query).

## Still unverified / limitations
- EOD snapshot query scans by symbol (no symbol index): ~17s sample run;
  acceptable pre-market, not intraday-grade.
- RS component still missing in CLI snapshots (no benchmark series wired);
  coverage caps at 70% until then. Fundamentals/news UNAVAILABLE by design.
- Open-positions input is a manual CSV; no broker/paper-log source yet
  (Phase 3 paper log). Existing-position risk uses entry/stop distance,
  not current price.
- Profitability unproven; no strategy validated. Phase 2/3 not started.
