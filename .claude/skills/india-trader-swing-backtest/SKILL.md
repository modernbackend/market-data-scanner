---
name: india-trader-swing-backtest
description: Run the repository's existing Phase 3 swing backtest over stored BSE EOD bars and report its unadjusted equal-weight universe proxy limitations.
---

# India swing backtest (stored EOD)

Use this skill when the user asks to reproduce the repository's existing Phase 3 backtest from the local market-data SQLite store.

## Run

From the repository root:

```bash
PYTHONPATH=src python3 -m stock_intel.cli backtest-swing \
  --db data/market/market_data.db \
  --test-start YYYY-MM-DD \
  --trades-out reports/phase3/swing-trades.csv
```

Omit `--db` to use the default market database. Omit `--test-start` to use the engine's deterministic split.

## Reporting constraints

- This command uses stored BSE EOD bars and the legacy same-code swing engine.
- Its benchmark is an equal-weight eligible-universe proxy, not NIFTY 50.
- Its input bars are unadjusted; split/bonus suspects are excluded and counted rather than silently adjusted.
- Keep this result distinct from Phase C adjusted-history evidence. Do not compare it as though it used actual ^NSEI adjusted history.
- Report train/test, trade count, costs, excluded corporate-action suspects, and all warnings.
- Research only: no order placement, broker credentials, or profitability claims.
