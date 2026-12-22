---
name: india-trader-adjusted-backtest
description: Run the Phase C adjusted-history swing backtest against actual NIFTY 50 (^NSEI) buy-and-hold evidence using the repository CLI.
---

# India adjusted-history backtest

Use this skill when the user requests adjusted-history swing strategy evidence versus NIFTY 50.

## Required inputs

- A stock-history CSV with columns: `symbol,trading_date,open,high,low,close,volume,adjustment_status,source`.
- A separate ^NSEI benchmark CSV with columns: `symbol,trading_date,open,high,low,close,volume,adjustment_status,source`; every `symbol` value must be `^NSEI`.
- Every row in both files must explicitly say `adjustment_status=ADJUSTED`; every row must carry a non-empty source label.
- A chronological `test_start` date. If omitted, the CLI selects a deterministic 70% common-history split; prefer an explicitly approved split for formal evidence.

## Run

From the repository root:

```bash
PYTHONPATH=src python3 -m stock_intel.cli backtest-adjusted \
  --bars path/to/adjusted_stocks.csv \
  --benchmark path/to/nifty50_adjusted.csv \
  --test-start YYYY-MM-DD \
  --trades-out reports/phaseC/adjusted-trades.csv
```

Optional: add `--capital INR` to override the profile's default capital.

## Evidence rules

- The benchmark file must contain actual NIFTY 50 `^NSEI` data, not an equal-weight stock proxy.
- Preserve the reported source and adjustment status. Yahoo Finance is tier-3 unofficial delayed; its delay is unknown and it is not an official exchange source.
- The engine truncates training history at the split and enables test signals only from `test_start`.
- Report train, test, and overall metrics separately; include charges and slippage.
- Never describe a negative or insufficient sample as profitable. Do not tune against the held-out test period.
- This is offline research and signal evidence only. Never place orders, request broker credentials, or claim execution.
- If required adjusted bars or provenance are missing, stop and report the gap. Do not substitute unadjusted prices or fabricate data.
