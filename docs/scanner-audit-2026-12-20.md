# Chartink Scanner Audit — 20 Dec 2026

Audit date: **20 Dec 2026** (Sunday, market closed). Snapshot session:
**Friday 18 Dec 2026**. Result counts below are that session's lists as seen
at audit time; free Chartink data is delayed and counts can move between
checks (SC07 moved 131 → 134 the same evening).

Merged into `config/scanners.yaml`: **20 enabled scanners** across
EMA/trend 3, RSI/momentum 3, volume breakout 3, price breakout 3, swing 2,
reversal/pullback 2, intraday momentum 2, relative strength 2 — plus two
retained-but-disabled records (SC02 broken, SC04 reserve). Total records 22.

"Loves" is Chartink popularity only. It is **not** performance evidence, and
no scanner page showed profitability backtest statistics — pages show
pass-count history only. The only backtest evidence in this system remains
the in-house cost-aware work on the seed 10
(`docs/reports/chartink-scanners-analysis.md`): SC01 intraday
(EOD exit) and SC08 swing are paper-trade candidates; nothing is proven
profitable, and swing scanners underperformed Nifty 200 buy-and-hold
2023–2026.

## Cross-cutting findings

- **Broad cash universe almost everywhere.** Nearly all audited additions
  scan all cash stocks, so ETFs, penny stocks and illiquid names are
  included by default. The NIFTY 200 + liquidity overlay
  (`filters.py` + `config/profile.yaml`: universe file, ₹50 price floor,
  100k average-volume floor, 60-bar history floor) is essential and runs
  before ranking; non-tradable rows rank below every tradable row and stay
  visible with flags.
- **No public Chartink API was found.** Premium adds realtime data/alerts
  (~₹780/mo at audit time). The sanctioned ingestion route is manual
  Copy/CSV export from the public scanner page (or paste); no login
  automation, no bypassing access controls. Saving scans/alerts needs a
  Chartink account — the user's decision, not automated here.
- **Popularity ≠ profitability.** The most-loved scanner in the set
  (Short term breakouts, 5,170 loves) has no liquidity filter; several
  0–1-love scanners are methodology references at best.
- **Titles/slugs lie.** SC07 is cash despite "Nifty 200 FnO", SC09 is
  bullish despite a "bearish" slug, SC11's slug says 10/20 EMA while its
  conditions are 9/21, SC22's "RS Rating" is a weighted-momentum formula.
  Conditions were transcribed from the pages, never inferred from names.

## Kept from the seed 10 (8 active)

| ID | Scanner | Category | Snapshot | Notes |
|---|---|---|---:|---|
| SC01 | [5 MIN EMA ORB BREAKOUT](https://chartink.com/screener/emi-orb-breakout) | intraday | 29 | Bidirectional; resolve direction per stock. Best intraday evidence (EOD exit). |
| SC03 | [ema vwap intraday 5 min](https://chartink.com/screener/ema-vwap-intraday-5-min) | intraday | 22 | Ignore two disabled condition rows. |
| SC05 | [Breakout-N200](https://chartink.com/screener/breakout-n200-2) | price breakout | 3 | Very selective near-52w breakout. |
| SC06 | [Nifty 200 Bullish Stocks](https://chartink.com/screener/nifty-200-bullish-stocks) | EMA/trend | 11 | EMA9≥EMA20 + RSI cross >60. Recategorised from RSI to EMA/trend for the audited quotas. |
| SC07 | [Breakout Nifty 200 FnO](https://chartink.com/screener/breakout-nifty-200-fno) | price breakout | 134 | Cash segment despite title; overlay mandatory. Weakest swing evidence. |
| SC08 | [NIFTY200 52 week breakout with volume](https://chartink.com/screener/nifty200-52-week-breakout-with-volume) | volume breakout | 3 | Best swing evidence; paper-trade candidate. |
| SC09 | [NSE200 RSI EMA 20 Bullish](https://chartink.com/screener/rsi-ema-20-bearish) | RSI | 19 | Bullish despite slug. |
| SC10 | [EMA+ST+RSI Combo](https://chartink.com/screener/ema-st-rsi-combo-bullish-today) | RSI | 0 | Recategorised from EMA to RSI for the audited quotas. |

## Disabled but retained (history/evidence preserved)

| ID | Scanner | Status | Reason |
|---|---|---|---|
| SC02 | [Vwap & EMA for Intraday](https://chartink.com/screener/vwap-ema-for-intraday) | disabled, signal-ineligible | Broken: same close must be both below and above VWAP; can never match (0 results). |
| SC04 | [VWAP & EMA Long trading strategy](https://chartink.com/screener/vwap-ema-long-trading-strategy) | reserve, disabled | Working version of SC02, but duplicates the VWAP/EMA intraday methodology and the intraday quota is 2 (SC01+SC03). Backtest sign-flipped across windows. Record and evidence kept; its 56 rows remain in the Fri 18 Dec sample file but no longer contribute to consensus. |

## Audited additions (12)

All segment = cash; overlay required. Snapshot = Fri 18 Dec 2026.

### EMA / trend
- **SC11 [9 EMA crossover 21 EMA](https://chartink.com/screener/copy-10-ema-crossover-20-ema-6)** — 145 loves, 1h, 29 stocks. EMA9>EMA21 cross, close>100, volume>100k. Flags: slug mismatch (10/20 vs 9/21); intraday-bar cross can repaint — confirm on bar close.
- **SC12 [Stock Scanner Golden Crossover](https://chartink.com/screener/stock-scanner-golden-crossover)** — 41 loves, daily, 4 stocks. SMA50 cross SMA200. Flag: no liquidity filter; slow/lagging by construction.

### RSI / momentum
- **SC13 [RSI Bullish Trend Stocks Breakout](https://chartink.com/screener/rsi-bullish-trend-stocks-breakout)** — 10 loves, daily/weekly/monthly, 35 stocks. RSI≥70 on all three timeframes. Flags: overbought/extension risk; ETFs included. Strength confirmation, not an entry trigger.

### Volume breakout
- **SC14 [Volume Breakout](https://chartink.com/screener/volume-breakout-23)** — 85 loves, daily, 49 stocks. Volume >3× SMA21 etc. Flag: no price-breakout condition — volume alone does not confirm direction.
- **SC15 [Volume Shockers](https://chartink.com/screener/volume-shockers)** — 680 loves, daily, 65 stocks. Volume >5× SMA20. Flags: penny/illiquid included; a volume shock can be distribution.

### Price breakout
- **SC16 [Short term breakouts](https://chartink.com/screener/short-term-breakouts)** — 5,170 loves, daily, 18 stocks. Max close(5) > max close(120) as of 6 days ago ×1.05, volume>SMA5, up day. Flag: no liquidity filter.

### Swing
- **SC17 [Swing trading between EMA 10 and 20](https://chartink.com/screener/swing-trading-btwn-ema-10-and-20)** — 28 loves, daily, 8 stocks. Close between EMA10/20 in uptrend, volume>500k. Flag: verify band logic on the page before trusting.
- **SC18 [Swing Potential Breakouts (Cash)](https://chartink.com/screener/swing-potential-breakouts-cash)** — 0 loves, daily, 19 stocks. Within 5% of 200-day high, consolidation. Flags: pre-breakout (no confirmation yet); ETFs included; no community validation.

### Reversal / pullback
- **SC19 [Stocks in 3-day pullback in uptrend](https://chartink.com/screener/stocks-in-3-day-pullback-in-uptrend)** — 18 loves, daily, 10 stocks, 10 condition rows. Flag: verify all rows on the page.
- **SC20 [Bullish reversal from low of Bollinger Band (daily)](https://chartink.com/screener/bullish-reversal-from-low-of-bollinger-band-daily-chart-1)** — 1 love, daily, 1 stock (VENTIVE, illiquid). **Weakest in set**: kept enabled only as a methodology reference at low consensus weight (0.25, honoured in `aggregate.py`) to preserve reversal/pullback breadth; its lone result fails the liquidity overlay. Demote to disabled if it stays this thin.

### Relative strength
- **SC21 [MM Trend Template](https://chartink.com/screener/mm-trend-template)** — 14 loves, daily, 291 stocks. Minervini template + SMA7/SMA65≥1.05. Flags: far too broad to rank raw; RS is not benchmark-relative.
- **SC22 [RS Rating 80](https://chartink.com/screener/rs-rating-80-4)** — 0 loves, daily, 141 stocks. Weighted-momentum formula >1.25, market cap 500–10000. Flags: title overstates (not a true RS rating); cap band excludes large caps, so it cannot confirm NIFTY 200 leaders.

## What did not change

- R:R gate (minimum 1:2 to Target 1) untouched — user decision pending.
- Manual execution only; no orders, no Chartink login/alerts automation.
- Permanent watchlist (GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO) always
  reported, scanner presence or not.

## Next evidence steps

Backtest SC11–SC22 in-house (point-in-time universe where possible, costs +
slippage, in/out-of-sample, regime splits) before any of them influences a
signal beyond consensus breadth; track prediction-vs-actual by scanner and
review at 30/60/90 trading days; demote losers via `signal_eligible: false`
rather than deleting history.
