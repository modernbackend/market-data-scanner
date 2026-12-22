# Phase B — India day-trade modules

Status: implemented 22 Dec 2026 on this branch (same PR #8); see docs/reports/phaseB-report.md. Originally a planning scaffold.

## Scope
1. Staged scanner: instrument master and liquidity pre-filter, discovery candidates, then fetch 5-minute provider bars only for selected top-N candidates. Reuse existing instrument, provider, and scanner modules.
2. ORB entry lifecycle: IST 5-minute opening range, completed close above range high, optional volume confirmation, configurable entry cutoff, and flat-before-close guard. Reuse existing India/IST, entry, and exit-planning modules.
3. Time Machine: replay each instrument's own recent 5-minute bars and prior occurrences of the same setup. Disclose sample size and uncertainty; small samples must not be presented as an edge. Reuse backtesting_v2.
4. Indian charges: delivery and intraday brokerage, STT, stamp duty, exchange transaction charges, GST, SEBI fees, DP charges where applicable, and slippage. Reuse IndianCostModel and existing sizing/simulation/backtesting interfaces. Rates must be sourced, dated, configurable, and qualified; no invented tariff values.

## Non-negotiable rules
- One phase per PR; this branch starts from main at 6a35bd1b0af3de5db06c9526221a16f76e290872.
- Write failing offline tests with synthetic fixtures before implementation.
- Mock the existing provider interface; no live data calls in tests.
- No hardcoded stock symbols, credentials, order placement, ML, or profitability claims.
- Do not edit backtester/paper-log/yfinance files owned by in-flight Phase 3 and Phase A branches.
- Inspiration only: independently implement ideas from jakeschincariol/day-trader-skill; do not copy code, names, text, or thresholds. Document inspiration and independent design in repository docs.

## Required validation
- Demonstrate staged provider-call counts and deterministic offline tests.
- Cover ORB session boundaries, incomplete bars, cutoff, stale data, and square-off.
- Cover replay look-ahead controls, instrument-local history, same-setup cohorts, and small-sample verdicts.
- Verify cost calculations against current authoritative statutory schedules and broker tariffs, including DP applicability.
- Run the full offline regression suite and report actual output.
- Inspect changed paths to confirm Phase A / Phase 3 owned files remain untouched.

Implementation evidence and still-unverified items: docs/reports/phaseB-report.md.
