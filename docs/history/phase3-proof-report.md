# Phase 3 proof report — backtest, paper log, BSE EOD refresh
Date: 22 Dec 2026 · Base: main 6a35bd1 (PR #6 merged) · Signals only,
manual execution, no orders/credentials/hardcoded symbols.

## Headline (honest, negative)
The approved swing rules, backtested with the SAME live signal code
net of Indian delivery charges and slippage, **lost money in both
train and untouched test periods**. No profitability is claimed; on
this evidence the rules as-is are not proven and should not be traded
live without change + re-proof.

| Period | Trades | Win% | Avg net R | Expectancy ₹ | Net P&L ₹ | Return on ₹2L | PF | Max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Train (to 2026-07-21) | 44 | 36.4 | -0.247 | -360.82 | -15,876 | -7.94% | 0.61 | -7.95% |
| Test (2026-07-22+, untouched) | 53 | 34.0 | -0.200 | -300.17 | -15,909 | -7.95% | 0.67 | -11.0% |
| Overall | 97 | 35.1 | -0.221 | -327.68 | -31,785 | -15.89% | 0.64 | -14.66% |

Benchmark (daily-rebalanced equal-weight eligible-universe proxy,
gross of costs, NOT an index — official index history UNAVAILABLE):
train +6.66%, test -2.17%, overall +4.35%. The strategy underperformed
the proxy in both periods. Gross P&L was -₹21,499; charges ₹10,286
(~32% of net loss — friction matters at this trade frequency).
Exit mix: stops 45/97, target2 13, EMA20 invalidation 17, time stop 9,
trailed stop 9, end-of-data 4. Stops dominate; avg hold 6.0 sessions.

## Method (same code as live)
- `signals.swing_levels` + `make_signal` + `risk.position_size` +
  `apply_portfolio_limits` + ranking trend/momentum/relvol components.
  Approved swing rules unchanged; no tuning on test period (rules were
  fixed before the run; split at 60% of calendar, test_start 2026-07-22).
- No look-ahead: signal at close t, trigger entry t+1..t+5 at
  max(open, trigger), gap above no-chase cancels, stop-first same bar.
- Partial 50% at T1, stop to entry (breakeven trail), rest to T2 /
  trailed stop / close<EMA20 (exit next open) / 15-session time stop.
- Charges (`backtest.delivery_charges`, config `charges:`): STT 0.1%
  both sides, stamp 0.015% buy, exchange txn 0.00375%/side (BSE
  approx), SEBI 0.0001%/side, brokerage 0.03% capped ₹20/order
  (documented assumption), GST 18% on brokerage+exchange+SEBI,
  DP ₹15.34/scrip/sell-day. Slippage 0.05%/side adverse on fills.
- Data: BSE EOD store, 260 sessions 2025-12-01..2026-12-21 after
  refresh (below); universe 909 equity-group symbols (series
  A/B/T/X/XT/M/MT/Z/MS; debt/ETF/govt excluded) with ≥120 bars,
  ever-liquid; point-in-time gates price ≥₹50, 20d avg vol ≥100k.
  Capital ₹200,000, risk 0.75%/trade, max 5 positions, total-risk cap.
- Corporate actions: NO CA file ingested, bars UNADJUSTED. Strong
  split/bonus suspects (factor-ratio + open-reflects-factor test)
  excluded and counted: 0 trades excluded. Adjustment framework
  exists (`corporate_actions.py`) but nothing was adjusted — no
  source data to adjust from. Weak suspects/circuit moves remain in
  data and may distort individual trades.
- Discovery deviation (stated): historical Chartink consensus cannot
  be replayed (no archive), so discovery = swing-setup scan over the
  eligible universe and score renormalised over trend/momentum/relvol.
  Levels, R:R gate, caps and sizing are identical to live.

## Paper-trade log
`tracking.append_paper_trades/record_paper_exit/paper_performance` +
`logs/paper_trades.csv`, wired into `cli report`: every BUY/SELL
SETUP with qty>0 is logged automatically with scanner IDs and regime,
idempotent by trade_key (signal_date|symbol|strategy|entry) —
reruns never duplicate. Partial exits tracked (open→partial→closed),
net P&L after itemised charges. `cli paper-performance` summarises.
Tests: dedup, partial, net< gross, scanner/regime retained.

## BSE EOD refresh
`eod.refresh_bse_eod` + `scripts/refresh_bse_eod.py` +
`cli eod-refresh-bse`: fetches each missing weekday's official BSE
UDiFF bhavcopy, one polite request/date, idempotent (stored dates
never refetched, PK dedup), failure leaves data untouched with
explicit WARNING and non-zero exit; 403/429 stops provider, no
evasion. **Run 22 Dec 2026: fetched 2026-12-21 OK — bars now current
to 2026-12-21** (was stale at 18 Dec).
Proposed schedule (parent adds; not changed here): id
`repo-bse-eod-refresh`, Mon–Fri 19:30 Asia/Kolkata,
`python3 scripts/refresh_bse_eod.py`, deliver summary to WhatsApp
chat, alert on non-zero exit. No secrets needed.

## Tests (real output)
Failing first: `AttributeError: module 'stock_intel.backtest' has no
attribute 'delivery_charges'`. After: phase3-proof 4/4 (charges
itemised, partial/trail/no-lookahead, paper dedup/partial/net,
refresh idempotent/failure-untouched). All suites **109/109**:
governance 21, instruments 10, phase1 11, phase2-data 11,
phase2-e2e 6, phase3.1 15+9+5, phase3-analytics 8, phase3-proof 4,
smoke 9. Audit PASS (0 production/scheduler equity tickers).
Secret/name scans clean on changed files.

## Still unverified / limitations
- Swing rules unprofitable on this evidence (above); any rule change
  needs a fresh untouched test period — do not tune on this test set.
- BSE-only bars; NSE EOD still MANUAL_REQUIRED (403). Survivorship:
  universe from currently-stored symbols; delisted names absent.
- No CA adjustment (no source); dividend/rights effects in prices.
- Scanner-consensus discovery not replayed; live score coverage 70%
  (RS/fundamentals/news unavailable) vs backtest technical score.
- Charges are documented approximations; verify vs contract note.
- Paper log starts now; zero closed paper trades yet — no live proof.
- Benchmark is an equal-weight proxy, gross of costs, not NIFTY.
- Backtest runtime ~60s over 909 symbols; EOD snapshot query still slow.
