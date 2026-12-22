# Phase C — adjusted-history swing evidence

Phase C adds a research-only adjusted-history backtest and an actual NIFTY 50
benchmark. It does not replace the legacy Phase 3 backtest or change live
signals, reports, schedules, or order execution.

## Inputs and provenance

The CLI consumes two local CSV files:

- Stock history: `symbol,trading_date,open,high,low,close,volume,adjustment_status,source`
- Benchmark history: `symbol,trading_date,open,high,low,close,volume,adjustment_status,source`, with every `symbol` value equal to `^NSEI`

Every row must carry `adjustment_status=ADJUSTED` and a non-empty `source`.
The benchmark file must represent actual NIFTY 50 `^NSEI`; the CLI
requires a `symbol` column and validates that its only value is `^NSEI`.
The backtest refuses missing/unknown/unadjusted history rather than silently
substituting raw EOD bars.

Yahoo Finance is tier-3 unofficial delayed data with unknown delay and no SLA.
Keep that label in the input `source` column. It is not an official exchange
source; verify critical history against official corporate-action-adjusted
exchange data when available.

## Run

```bash
PYTHONPATH=src python3 -m stock_intel.cli backtest-adjusted \
  --bars path/to/adjusted_stocks.csv \
  --benchmark path/to/nifty50_adjusted.csv \
  --test-start YYYY-MM-DD \
  --trades-out reports/phaseC/adjusted-trades.csv
```

Use `--capital INR` to override configured default capital. The train/test
split is chronological. Training data is physically truncated at the split;
test signals are enabled only on or after `test_start`. The test tail cannot
rewrite training metrics. Entry signals are known at the close and the earliest
fill is a later session. Same-bar ambiguity is resolved stop-first.

## Outputs

The JSON summary includes:

- Strategy train, test, and overall metrics.
- Actual ^NSEI buy-and-hold train, test, and overall returns.
- Trade-level delivery charges and adverse slippage in INR.
- Corporate-action suspect exclusions and pending unfilled entries.
- Source and adjustment-status labels for the benchmark.

Trade CSV includes `gross_pnl` before slippage, `gross_pnl_after_slippage`,
`slippage_inr`, `charges_inr`, and `net_pnl`. The net figure deducts
both estimated slippage and itemised delivery charges.

## Interpretation

Do not tune rules against the held-out test period. Report negative outcomes,
small samples, missing coverage, and data limitations plainly. A backtest is
not evidence of future profitability. This is signal research only: no broker
credentials, order placement, or automatic execution.

## Reported Phase C run (22 Dec 2026)

Muse's full validation and adjusted-history research results, including the universe-bias, exposure-mismatch, benchmark-underperformance, and data-provenance caveats, are documented in [`docs/reports/phaseC-adjusted-backtest-report.md`](reports/phaseC-adjusted-backtest-report.md). The held-out strategy result was +4.03% on the assumed ₹2 lakh capital versus +7.11% for ^NSEI buy-and-hold; this is not a profitability claim.
