# Phase A — Yahoo Finance (yfinance) tier-3 provider + NSE calendar + benchmark RS

Signals/research only. No orders, no credentials, no login, no hardcoded
equity symbols, no profitability claims. This is an independent
implementation; general offline-fixture / partial-result-honesty practice
was inspired by the review in
`docs/research/day-trader-skill-integration-assessment.md` — no upstream
code, names, text or thresholds are copied.

## What it is

`src/stock_intel/yfinance_provider.py: YFinanceProvider` implements the
existing `market_data.MarketDataProvider` interface (`OHLCVBar`/`Quote`
records, provenance on every bar). Yahoo Finance data is **tier-3:
unofficial, delayed, no SLA**; every record's source string says
`yfinance tier3 unofficial delayed` and status is `SECONDARY`. Official
exchange EOD remains the verified source.

- Ticker mapping is dynamic: caller symbol + `.NS` (NSE) / `.BO` (BSE).
  The only constant is the NIFTY 50 index identifier `^NSEI`.
- Transport: the optional `yfinance` package if installed (documented
  as a commented optional dependency in `requirements.txt`); otherwise
  a stdlib urllib call to Yahoo's public chart endpoint. Both feed the
  same parser. Tests inject a mock transport and run fully offline.
- Adjusted prices: when `adjclose` is present, ratio `adjclose/close`
  scales open/high/low/close, `adjusted_close` is set and
  `adjustment_status="ADJUSTED"` (volume unadjusted). When absent, raw
  prices are kept with `adjustment_status="UNKNOWN"` — never invented.
- `fetch_instruments` raises `ProviderUnavailable` (capability
  `supported=False`): the exchange instrument master stays authoritative.
- Quotes are delayed; `delay_seconds=None` (unknown, not faked).

## Cache, throttle, retry, failure

- SQLite cache in its own `yfinance_cache` table at the configured path
  (`config/profile.yaml: yfinance.cache_path`), keyed by exact
  ticker/interval/range with a TTL; expired entries refetch.
- Sequential `fetch_many` batch with a configurable minimum interval
  between upstream calls; transient failures retry with exponential
  backoff. HTTP 403/429 are hard stops for this provider (no retry).
- Final failure raises `ProviderUnavailable` and records a warning on
  `provider.warnings`. **No silent fallback** to another source, stale
  cache or fabricated data. Partial batch failure leaves the symbol
  absent with a recorded warning; callers must check coverage.

## Quality checks

- Zero-volume and non-positive/missing-price bars are dropped with
  counts in `provider.last_quality` (`rows_seen/rows_kept/
  dropped_zero_volume/dropped_bad_price`).
- `last_bar_calendar_check(bars, as_of)` vs the NSE calendar:
  `OK | STALE | NON_TRADING_DAY_BAR | UNAVAILABLE`. Note `as_of` is the
  expected last completed session: pre-market/intraday callers should
  pass the previous session, or today's still-forming bar will read as
  expected and yesterday's completed bar as STALE.
- `compare_with_stored(fetched, stored, discrepancy_pct=...)` compares
  overlapping closes against stored bars (e.g. official BSE EOD) and
  flags differences above `data_quality.yfinance_discrepancy_pct`
  (default 1.0%). Caveat: fetched closes are adjusted, stored EOD is
  unadjusted, so bars around corporate actions can legitimately flag —
  flagged means "review", not "wrong". No overlap → `UNAVAILABLE`.

## NSE calendar

`india.py` keeps IST 09:15–15:30 session handling and now loads
`config/nse_holidays.json`: the official NSE trading-holiday list
(CM segment, calendar 2026) retrieved 2026-12-22 from the NSE
holiday-master API with source attribution in the file.
`load_market_calendar()` / `is_trading_day(day)` use it; a missing or
unparseable file degrades explicitly to the seeded known holiday only
(status `UNAVAILABLE` in `load_holiday_file()`), never an invented list.
Refresh the file from the official source for later years; special
sessions (e.g. Muhurat) are not modelled, and BSE holidays are not
asserted from this file.

## Benchmark + relative strength wiring

- `fetch_benchmark(provider, start, end)` fetches `^NSEI` and returns
  bars + close series + label
  `NIFTY 50 (^NSEI, yfinance unofficial delayed)`, ready for the
  existing `analytics.regime.classify_regime(benchmark_close=...,
  benchmark_label=...)` and
  `analytics.relative_strength.compute_relative_strength(...)`.
- `resolve_benchmark(...)`: missing benchmark → `(None, None,
  [UNAVAILABLE warning])`. A proxy is used only when the caller
  explicitly supplies it **with a label**; unlabelled proxies are
  refused and a proxy is never renamed to the index.
- CLI: `build_snapshots(..., bars_by_symbol=..., benchmark_close=...,
  benchmark_label=...)` computes date-aligned `rs_vs_bench_pp` (63
  common sessions) into snapshots; ranking's existing relative-strength
  component (weight 10) then counts toward score coverage. Without a
  benchmark, RS stays missing and coverage shows it.
- Live fetch is **opt-in**: `config/profile.yaml: yfinance.enabled`
  defaults to `false`; `cli report --yfinance` enables it for one run
  (benchmark + dynamically discovered symbols only), printing
  UNAVAILABLE/discrepancy/calendar notes instead of hiding them.

## Tests

`tests/test_phaseA_yfinance.py` — 19 offline tests, synthetic payloads
via mock transport: mapping, adjusted math, cache hit, throttle/backoff,
failure-with-warning, 429 hard stop, quality drops, calendar,
discrepancy flag, benchmark label/RS wiring, config defaults.
