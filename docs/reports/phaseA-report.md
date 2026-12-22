# Phase A Report — yfinance tier-3 provider, NSE calendar, benchmark RS

- Date: 22 Dec 2026 (IST)
- Base: `main` @ `6a35bd1` (Merge PR #6, Phase 2)
- Branch: `feature/phaseA-yfinance`
- PR: #7 https://github.com/modernbackend/market-data-scanner/pull/7 (not merged by the author)
- Local commit: `dd7c408`; first remote push commit: `88948c67a843b2689c00071aced4746ee17c6f48`
- Scope: Phase A only. Signals/research only — no orders, no
  credentials, no hardcoded equity symbols, no ML, no profitability
  claims. Independent implementation; Day Trader material was
  inspiration only (offline fixtures / partial-result honesty), no
  copied code, names, text or thresholds.

## What was built

1. `src/stock_intel/yfinance_provider.py` — `YFinanceProvider`
   (`MarketDataProvider`): name `yfinance`, kind
   `tier3-unofficial-delayed`; every record source-labelled
   `yfinance tier3 unofficial delayed`, status `SECONDARY`.
   Dynamic `.NS`/`.BO` mapping; only constant is the `^NSEI` index
   identifier. `fetch_ohlcv/quotes/intraday` implemented;
   `fetch_instruments` raises `ProviderUnavailable` (capability
   false). Transport: optional `yfinance` package if installed, else
   stdlib Yahoo chart endpoint (same parser); optional dependency
   documented as a comment in `requirements.txt` (package is not
   installed in this environment; pandas is present).
   Adjusted OHLC via `adjclose/close` ratio, `ADJUSTED` status;
   missing adjclose → raw prices + `UNKNOWN`, never invented.
2. SQLite cache (own `yfinance_cache` table, path from config),
   sequential throttled `fetch_many`, retry with exponential backoff
   (injectable transport/sleep/clock), HTTP 403/429 hard stop,
   failure → `ProviderUnavailable` + recorded warning, no silent
   fallback.
3. Quality: zero-volume / bad-price bars dropped with counts
   (`last_quality`); `last_bar_calendar_check` vs NSE calendar;
   `compare_with_stored` flags close diffs above
   `data_quality.yfinance_discrepancy_pct` (default 1.0%) vs stored
   EOD overlap, `UNAVAILABLE` when no overlap.
4. NSE calendar in `india.py` (IST 09:15–15:30) loading
   `config/nse_holidays.json`. The official NSE holiday-master API
   was fetched successfully (HTTP 200, one polite request; a second
   read retrieved the full body after the first was truncated):
   CM segment, 20 holidays for 2026 including 25 Dec 2026 Christmas,
   with source attribution in the file. No ASK_OWNER fallback needed
   for 2026; later years need a refresh from the same source.
5. Benchmark: `fetch_benchmark` (^NSEI) + label
   `NIFTY 50 (^NSEI, yfinance unofficial delayed)` for the existing
   regime/RS `benchmark_close`/`benchmark_label` params;
   `resolve_benchmark` returns explicit UNAVAILABLE and accepts a
   proxy only if caller-supplied **and labelled**. CLI
   `build_snapshots(bars_by_symbol=..., benchmark_close=...,
   benchmark_label=...)` computes date-aligned `rs_vs_bench_pp`;
   ranking's existing RS component (weight 10) then counts in score
   coverage. `cli report --yfinance` is the opt-in live path;
   `config/profile.yaml: yfinance.enabled` defaults to `false`.

## Failing tests first (real output)

`tests/test_phaseA_yfinance.py` was written before implementation:

```
Traceback (most recent call last):
  File "tests/test_phaseA_yfinance.py", line 15, in <module>
    from stock_intel.india import (IST, is_trading_day, load_holiday_file,
ImportError: cannot import name 'is_trading_day' from 'stock_intel.india'
```

## Test results (offline, synthetic fixtures, mock transport)

Phase A suite: **19/19 PASS** (mapping, adjusted math, missing-adjclose
UNKNOWN, quality drops with counts, cache hit with no second transport
call incl. fresh instance, throttle/backoff, failure warning with no
fallback, 429 no-retry, partial batch, quotes/intraday labels,
calendar, last-bar check, discrepancy flag, benchmark label/series,
missing-benchmark UNAVAILABLE + labelled-proxy-only, regime/RS label
passthrough, CLI snapshot RS + ranking coverage +10, config opt-in).

All suites (no pytest in this environment; each file's own runner):

```
test_dynamic_universe_governance.py  exit=0  21 PASS
test_instruments.py                  exit=0  10 PASS
test_phase1_safety.py                exit=0  11 PASS
test_phase2_data.py                  exit=0  11 PASS
test_phase2_end_to_end.py            exit=0   6 PASS
test_phase31_ca_discontinuities.py   exit=0   5 PASS
test_phase31_modules.py              exit=0  15 PASS
test_phase31_rs.py                   exit=0   9 PASS
test_phase3_analytics.py             exit=0   8 PASS
test_phaseA_yfinance.py              exit=0  19 PASS
test_smoke.py                        exit=0   9 PASS
Total: 124/124 PASS
```

Hardcoded-symbol audit (`scripts/audit_hardcoded_symbols.py --no-crons`):

```
verdict PASS (0 production/scheduler equity-ticker findings)
```

(The generated evidence JSON was not committed: it embeds clone-local
absolute paths and would churn thousands of lines.)
Secret/owner-name scan over all touched files: clean.

## Live verification (separate, minimal, throttled, labelled)

One script run (kept outside the repo), 1.5s throttle, cache in /tmp:
benchmark `^NSEI` plus 2 symbols read dynamically from
`data/universe/nifty200.txt` (names/prices withheld here per
no-hardcoded-symbols governance), 150-day window, stdlib transport
(yfinance package not installed):

```
BENCHMARK NIFTY 50 (^NSEI, yfinance unofficial delayed): bars=101
  first=2026-07-27 last=2026-12-21 adj=ADJUSTED
  quality rows_seen=102 rows_kept=101 dropped_zero_volume=1
calendar check: STALE (last 2026-12-21, expected 2026-12-22)
symbol 1: bars=101 last=2026-12-22 adj=ADJUSTED
  quality rows_seen=102 dropped_bad_price=1; RS63 vs benchmark +11.04pp
symbol 2: bars=102 last=2026-12-22 adj=ADJUSTED
  quality rows_seen=102 dropped_bad_price=0; RS63 vs benchmark -4.18pp
warnings: []
```

Honest notes: the run happened during the 22 Dec session; equity bars
already included a 22 Dec (still-forming) bar while the benchmark's
latest usable bar was 21 Dec (one zero-volume row dropped), so the
calendar check correctly flagged STALE against `as_of=2026-12-22`.
Callers checking pre-market/intraday should pass the previous session
as `as_of` (documented). This verifies transport+parsing+RS wiring
only; it is not evidence of data accuracy vs official EOD.

## Files

- `src/stock_intel/yfinance_provider.py` (new)
- `src/stock_intel/india.py` (holiday-file loader + `is_trading_day`)
- `src/stock_intel/cli.py` (snapshot RS wiring, `--yfinance` opt-in)
- `config/nse_holidays.json` (new, sourced), `config/profile.yaml`
  (`yfinance:` section, `data_quality.yfinance_discrepancy_pct`)
- `requirements.txt` (optional yfinance comment)
- `tests/test_phaseA_yfinance.py` (new, 19 offline tests)
- `docs/phaseA-yfinance.md` (new), `README.md`, `CHANGELOG.md`,
  this report

## Still unverified / open

- Accuracy vs official exchange EOD at scale (discrepancy checker
  exists; no stored-EOD overlap comparison was run live).
- `yfinance` package transport path (not installed here; stdlib path
  verified live, package path shares the parser but is unexercised).
- Intraday interval behaviour live (offline-tested only); Yahoo
  intraday history limits/partial-bar semantics.
- Holiday file covers 2026 only; BSE holidays and special sessions
  (e.g. Muhurat) not modelled. Refresh yearly from the official source.
- Cache is exact-range keyed (overlapping ranges refetch); TTL expiry
  behaviour offline-tested only via cache-hit path.
- Whether tier-3 data should feed live scheduled reports at all is an
  owner decision; default remains off.
- Profitability: unproven, as before. Nothing here changes that.
