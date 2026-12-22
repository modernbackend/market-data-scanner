# Phase C report — adjusted-history swing evidence vs NIFTY 50

**Status:** Research result; draft PR pending owner review  
**Run performed by:** Muse, on a fresh clone of PR #12 head `96fa420`  
**Run date:** 22 December 2026  
**Capital assumption:** ₹200,000  
**Held-out test start:** 1 July 2026

## Executive summary

The adjusted-history swing strategy produced a positive net result in this particular historical run, but the held-out test period **underperformed the NIFTY 50 benchmark**. The result is not evidence of a durable or repeatable trading edge. Universe construction is exposed to survivorship/lookahead bias, strategy and benchmark exposure are not comparable, the test sample is small, and the underlying market data is tier-3 unofficial delayed data.

**Conclusion: Phase C does not establish profitability. Do not treat these results as a live-trading recommendation or as proof that the strategy is profitable.**

## Validation status

Muse reports the following results from a fresh checkout at PR #12 head `96fa420`:

| Validation | Result |
|---|---:|
| Full offline suite | **139/139 PASS**, exit 0 |
| Focused Phase C acceptance tests | **6/6 PASS**, exit 0 |
| Adjusted CLI help | PASS, exit 0 |

The full suite comprised governance (21), instruments (10), Phase 1 (11), Phase 2 data (11), Phase 2 E2E (6), Phase 3.1 CA (5), Phase 3.1 modules (15), Phase 3.1 RS (9), Phase 3 analytics (8), Phase 3 proof (4), Phase A (19), Phase B (5), Phase C (6), and smoke (9). Reported warnings were pandas FutureWarnings and synthetic yfinance failure warnings in tests.

Commands reported by Muse:

```bash
for test in tests/test_*.py; do
  echo "===== $test ====="
  PYTHONPATH=src python3 "$test" || exit 1
done

PYTHONPATH=src python3 tests/test_phasec_adjusted_backtest.py

PYTHONPATH=src python3 -m stock_intel.cli backtest-adjusted --help
```

The test suite validates code contracts and synthetic fixtures. It does not, by itself, validate the quality or representativeness of the historical market sample.

## Market data and universe

Muse reports that the adjusted-history run used the existing `YFinanceProvider`, throttled at one second, with source label `yfinance tier3 unofficial delayed` on every row.

| Input | Coverage | Adjustment status | Date range |
|---|---:|---:|---|
| Stocks | 50 symbols; 24,433 rows | 24,433 ADJUSTED (100%) | 2024-12-02 to 2026-12-22 |
| NIFTY 50 benchmark (`^NSEI`) | 508 rows | 508 ADJUSTED (100%) | 2024-12-02 to 2026-12-21 |

The stock universe was the top 50 by average turnover over approximately the last 90 days of stored BSE EOD data, intersected with the **current** NIFTY 200 list.

### Universe bias and data limitations

- Using current liquidity and current NIFTY 200 membership to construct a historical universe introduces **survivorship and lookahead-in-universe bias**. The historical sample does not reconstruct point-in-time membership or point-in-time liquidity.
- Recently listed securities have shorter histories, so coverage is not uniform across symbols.
- Yahoo Finance is a tier-3, unofficial, delayed source with unknown delay and no SLA. The source label is preserved, but this is not equivalent to an official exchange-adjusted dataset.
- The benchmark data ends on 21 December while stock data extends to 22 December. The report does not claim identical final-session coverage across all inputs.
- Although all supplied rows were marked ADJUSTED, the label and provider provenance do not independently certify every corporate action or adjustment against official exchange records.

## Backtest configuration

Muse ran:

```bash
PYTHONPATH=src python3 -m stock_intel.cli backtest-adjusted \
  --bars adjusted_stocks.csv \
  --benchmark nifty50_adjusted.csv \
  --test-start 2026-07-01 \
  --capital 200000 \
  --trades-out phaseC_trades.csv
```

The CLI exited 0 and reported 185 trades. The split was chronological: training through 30 June 2026 and held-out test from 1 July 2026 onward. The strategy used the configured position caps and trading-cost/slippage model; benchmark return is close-to-close buy-and-hold.

## Results

| Period | Trades | Win rate | Average net R | Net P&L | Return on ₹2L capital | Profit factor | Max drawdown | ^NSEI buy-and-hold |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Train (through 2026-06-30) | 136 | 47.1% | 0.035 | +₹7,875 | +3.94% | 1.08 | -9.70% | -1.69% |
| Test (2026-07-01 onward) | 49 | 51.0% | 0.107 | +₹8,065 | +4.03% | 1.25 | -5.42% | +7.11% |
| Overall | 185 | 48.1% | 0.054 | +₹15,940 | +7.97% | 1.12 | -9.70% | +5.30% |

### Key interpretation

1. **The test underperformed the benchmark.** The strategy returned +4.03% on the assumed ₹2 lakh capital in the held-out period, compared with +7.11% for ^NSEI buy-and-hold. The strategy lagged by 3.08 percentage points.
2. **Exposure is mismatched.** Strategy returns are measured against ₹2 lakh capital with position caps and therefore are not necessarily fully invested. The benchmark is a fully invested close-to-close buy-and-hold series. This is not a like-for-like risk or exposure comparison; benchmark outperformance is still a clear descriptive result, but it is not a controlled comparison of equal capital utilisation.
3. **The held-out sample is small.** The test contains 49 trades. A positive result over this sample is not sufficient to establish statistical robustness or generalisability.
4. **Universe construction is biased.** Current NIFTY 200 membership and recent turnover were used to select the historical stock universe. Historical constituents and historical liquidity were not reconstructed point-in-time.
5. **Data quality is bounded by the provider.** The yfinance source is unofficial, delayed, and has unknown delay. ADJUSTED labels were present on all rows, but official exchange verification remains a limitation.
6. **Comparison with Phase 3 is not apples-to-apples.** Phase 3's earlier unadjusted BSE run reported -15.89%. Phase C uses a different universe, period, adjusted prices, and benchmark method. The difference cannot be attributed to one factor and should not be presented as a strategy improvement.

Muse also reported **0 corporate-action suspect exclusions** and **4 pending unfilled entries**.

## Overall conclusion and next steps

Phase C demonstrates that the adjusted-history backtest path, benchmark reporting, and test harness execute successfully on the reported run. It does **not** demonstrate a profitable strategy. The held-out test underperformed ^NSEI, while universe bias, exposure mismatch, small test sample, and tier-3 data provenance constrain interpretation.

Before using this evidence to make any strategy decision, a future research phase would need to address point-in-time universe membership and liquidity, improve data provenance/official adjustment verification, and compare strategy and benchmark on matched capital exposure and risk. Any further tuning must preserve a genuinely untouched evaluation period.

**No orders were placed. No broker credentials were used. No profitability claim is made.**

## Provenance

All execution results and market-data counts in this report are attributed to Muse's 22 December 2026 run, as posted on coordination PR #11. They were not independently executed by ChatGPT. Refer to PR #11 for Muse's exact command/output and run caveats.
