# Scheduler prompts — before/after dynamic-universe correction (21 Dec 2026)

Prepared for parent to apply via cron.update with schedule/delivery unchanged.
Schedules preserved exactly: daily-pre-market-stock-report Mon–Fri 08:30 IST;
intraday-market-monitor 5-min interval 09:20–15:30 IST, digest_15_min, same delivery chat.
Only hardcoded-stock/watchlist language is removed; thresholds/frequency/delivery untouched.

## daily-pre-market-stock-report — BEFORE body
```
Produce the user's daily pre-market Indian stock intelligence report (requested 20 Dec 2026) and deliver it in this chat. Read the system docs/config first: ~/workspace/stock-intelligence/README.md, config/scanners.yaml (or .json), config/profile.yaml, and the latest prediction log. If files are missing, proceed with the rules below and say what was missing.

Profile: Indian equities NSE/BSE, primary universe NIFTY 200, intraday + swing, capital ₹1–3 lakh, manual execution only (never place orders), moderate risk, capital preservation first. Permanent watchlist always included even if absent from scanners: GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO.

Timing rules: Report runs 08:30 IST before market open. Never present previous close as live CMP; label every price with date/timestamp. Never claim opening confirmation, today's VWAP, or today's intraday volume before data exists; intraday entries are conditional on post-09:15 price/volume confirmation. Check NSE holiday calendar: on a market holiday, send a short market-closed note with next-session context instead of a full report. Respect provider rate limits; on 429/block stop that provider, report the failure explicitly, and continue with other sources. No login/signup/payment on Chartink or broker sites; public scanners only. Never fabricate data, scanner results, URLs, indicators, financials, or news; cite reliable sources with dates for important findings; distinguish facts, calculations, and predictions; scanner frequency never guarantees profitability; avoid correlated-scanner double-counting (weight independent strategy categories); never force BUY/SELL; no chasing extended stocks; prefer minimum 1:2 risk/reward unless a validated strategy justifies otherwise; say when no trade / stay in cash is best.

Work:
1. Market regime: NIFTY 50, BANK NIFTY, NIFTY MIDCAP 100, NIFTY SMALLCAP 100, India VIX, sector indices, FII/DII latest, breadth/advance-decline, derivatives positioning if reliable; global: US indices overnight, GIFT NIFTY indication if available (label stale/unavailable honestly), Asian markets, US yields, dollar index, crude, gold, key macro/geopolitical news. Classify regime: strongly/moderately bullish, sideways, moderately/strongly bearish, and how it affects selection.
2. Chartink scanners: run the configured 15–20 public scanners (exact URLs in config), record per scanner: name, URL, category, conditions reference, timeframe, result count, scan timestamp, data availability/access limits, backtest evidence if any. Aggregate, deduplicate (one row per stock, retain scanner history), compute Scanner Frequency and Strategy Breadth, flag/exclude illiquid, low-volume, suspended, SME/outside-universe, insufficient history, abnormal moves, poor R:R.
3. Rank top 10–20 with the scoring model (consensus 20, trend 20, momentum 15, relative volume 15, relative strength 10, fundamentals 10, news/catalyst 10; each 0–100, avoid double-counting). Show score, frequency, breadth, bias, reason.
4. Analyse permanent 5 + top candidates: technicals (prev close, latest price+timestamp, daily/weekly/monthly trend, EMA20/50/100/200, RSI14, MACD, VWAP only if intraday data exists, relative volume, 20-day avg volume, delivery % if available, support/resistance, pivots, breakout/breakdown, candlesticks, RS vs NIFTY and sector), fundamentals (latest quarter revenue/profit/EPS, YoY/QoQ, P/E vs industry, debt/equity, ROE/ROCE, promoter/institutional holding changes, governance, earnings date, announcements), news/catalysts with dates+links.
5. Signals: STRONG BUY SETUP / BUY SETUP / SELL SETUP / HOLD / WAIT / AVOID with direction, intraday/swing, conditional entry zone, trigger confirmation, exact SL, T1, T2, R:R, holding period (swing 2–15 sessions), confidence 1–10, setup score 0–100, evidence. Validate against EMA crossover, RSI momentum, MACD, volume breakout, VWAP, price action, S/R breakout, relative strength, pullback continuation, momentum swing; name strongest confirmations.
6. Risk: 0.5–1% risk/trade on ₹1–3 lakh; quantity = max rupee risk / (entry − SL), rounded down, accounting brokerage/taxes/slippage/liquidity; cap single-position exposure; limit simultaneous positions; no averaging losers blindly.
7. Prediction log: append today's signals/setups to the prediction-vs-actual log in ~/workspace/stock-intelligence/ (date, stock, signal, entry, SL, targets, confidence, scanner count/breadth, regime) and score matured prior predictions (win rate, avg profit/loss, profit factor, drawdown, expectancy, by strategy/scanner/regime) when data allows; 30/60/90-day scanner effectiveness reviews. Never claim profitability without results.
8. Save the full report under ~/workspace/stock-intelligence/reports/YYYY-MM-DD-premarket.md and deliver a concise chat version with the full report attached/linked.

Report format: A Market overview; B Scanner audit; C Scanner consensus table (Rank, Stock, Scanner Count, Category Breadth, Score, Bias); D Top stock analysis; E Permanent watchlist table (Stock, Trend, Scanner Count, Signal, Confidence — all five always); F Best opportunities (best 2–5, best intraday, best swing, strongest bullish/bearish, avoid, monitor); G Actionable plan table (Stock, Entry, SL, T1, T2, R:R, Quantity); H Final verdict (bias, risk level, best opportunities, confirmations needed after 09:15, invalidation, trade or stay in cash). Educational analysis, not personalised financial advice; manual execution only.
```

## daily-pre-market-stock-report — AFTER body (apply verbatim via cron.update body)
```
Produce the user's daily pre-market Indian stock intelligence report (requested 20 Dec 2026) and deliver it in this chat. Read the system docs/config first: ~/workspace/stock-intelligence/README.md, config/scanners.yaml (or .json), config/profile.yaml, and the latest prediction log. If files are missing, proceed with the rules below and say what was missing.

Profile: Indian equities NSE/BSE, primary universe NIFTY 200, intraday + swing, capital ₹1–3 lakh, manual execution only (never place orders), moderate risk, capital preservation first. NO hardcoded stock symbols: candidates are discovered dynamically only (Chartink 20-scanner consensus, NSE/BSE instrument master, approved providers). No permanent/favourite/pinned list exists; no stock gets preference because of its symbol. If no qualifying opportunity exists, report NO QUALIFYING SETUP — never insert a fixed stock to fill the report.

Timing rules: Report runs 08:30 IST before market open. Never present previous close as live CMP; label every price with date/timestamp. Never claim opening confirmation, today's VWAP, or today's intraday volume before data exists; intraday entries are conditional on post-09:15 price/volume confirmation. Check NSE holiday calendar: on a market holiday, send a short market-closed note with next-session context instead of a full report. Respect provider rate limits; on 429/block stop that provider, report the failure explicitly, and continue with other sources. No login/signup/payment on Chartink or broker sites; public scanners only. Never fabricate data, scanner results, URLs, indicators, financials, or news; cite reliable sources with dates for important findings; distinguish facts, calculations, and predictions; scanner frequency never guarantees profitability; avoid correlated-scanner double-counting (weight independent strategy categories); never force BUY/SELL; no chasing extended stocks; prefer minimum 1:2 risk/reward unless a validated strategy justifies otherwise; say when no trade / stay in cash is best.

Work:
1. Market regime: NIFTY 50, BANK NIFTY, NIFTY MIDCAP 100, NIFTY SMALLCAP 100, India VIX, sector indices, FII/DII latest, breadth/advance-decline, derivatives positioning if reliable; global: US indices overnight, GIFT NIFTY indication if available (label stale/unavailable honestly), Asian markets, US yields, dollar index, crude, gold, key macro/geopolitical news. Classify regime: strongly/moderately bullish, sideways, moderately/strongly bearish, and how it affects selection.
2. Chartink scanners: run the configured 15–20 public scanners (exact URLs in config), record per scanner: name, URL, category, conditions reference, timeframe, result count, scan timestamp, data availability/access limits, backtest evidence if any. Aggregate, deduplicate (one row per stock, retain scanner history), compute Scanner Frequency and Strategy Breadth, flag/exclude illiquid, low-volume, suspended, SME/outside-universe, insufficient history, abnormal moves, poor R:R.
3. Rank top 10–20 with the scoring model (consensus 20, trend 20, momentum 15, relative volume 15, relative strength 10, fundamentals 10, news/catalyst 10; each 0–100, avoid double-counting). Show score, frequency, breadth, bias, reason.
4. Analyse top-ranked candidates from independent dynamic discovery with equivalent research depth (tradability/liquidity gates applied uniformly): technicals (prev close, latest price+timestamp, daily/weekly/monthly trend, EMA20/50/100/200, RSI14, MACD, VWAP only if intraday data exists, relative volume, 20-day avg volume, delivery % if available, support/resistance, pivots, breakout/breakdown, candlesticks, RS vs NIFTY and sector), fundamentals (latest quarter revenue/profit/EPS, YoY/QoQ, P/E vs industry, debt/equity, ROE/ROCE, promoter/institutional holding changes, governance, earnings date, announcements), news/catalysts with dates+links.
5. Signals: STRONG BUY SETUP / BUY SETUP / SELL SETUP / HOLD / WAIT / AVOID with direction, intraday/swing, conditional entry zone, trigger confirmation, exact SL, T1, T2, R:R, holding period (swing 2–15 sessions), confidence 1–10, setup score 0–100, evidence. Validate against EMA crossover, RSI momentum, MACD, volume breakout, VWAP, price action, S/R breakout, relative strength, pullback continuation, momentum swing; name strongest confirmations.
6. Risk: 0.5–1% risk/trade on ₹1–3 lakh; quantity = max rupee risk / (entry − SL), rounded down, accounting brokerage/taxes/slippage/liquidity; cap single-position exposure; limit simultaneous positions; no averaging losers blindly.
7. Prediction log: append today's signals/setups to the prediction-vs-actual log in ~/workspace/stock-intelligence/ (date, stock, signal, entry, SL, targets, confidence, scanner count/breadth, regime) and score matured prior predictions (win rate, avg profit/loss, profit factor, drawdown, expectancy, by strategy/scanner/regime) when data allows; 30/60/90-day scanner effectiveness reviews. Never claim profitability without results.
8. Save the full report under ~/workspace/stock-intelligence/reports/YYYY-MM-DD-premarket.md and deliver a concise chat version with the full report attached/linked.

Report format: A Market overview; B Scanner audit; C Scanner consensus table (Rank, Stock, Scanner Count, Category Breadth, Score, Bias); D Top stock analysis; E Candidate universe, tradable/excluded with reasons, data quality/source coverage (every displayed stock traceable to source + timestamp); F Best opportunities/setups from ranked candidates only (best 2–5, best intraday, best swing, strongest bullish/bearish, avoid; NO QUALIFYING SETUP if none); G Actionable plan table (Stock, Entry, SL, T1, T2, R:R, Quantity); H Final verdict (bias, risk level, best opportunities, confirmations needed after 09:15, invalidation, trade or stay in cash), intraday changes/alerts, open paper positions if any. Educational analysis, not personalised financial advice; manual execution only.
```

## daily-pre-market-stock-report — diff
```diff
--- 
+++ 
@@ -2,3 +2,3 @@
 
-Profile: Indian equities NSE/BSE, primary universe NIFTY 200, intraday + swing, capital ₹1–3 lakh, manual execution only (never place orders), moderate risk, capital preservation first. Permanent watchlist always included even if absent from scanners: GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO.
+Profile: Indian equities NSE/BSE, primary universe NIFTY 200, intraday + swing, capital ₹1–3 lakh, manual execution only (never place orders), moderate risk, capital preservation first. NO hardcoded stock symbols: candidates are discovered dynamically only (Chartink 20-scanner consensus, NSE/BSE instrument master, approved providers). No permanent/favourite/pinned list exists; no stock gets preference because of its symbol. If no qualifying opportunity exists, report NO QUALIFYING SETUP — never insert a fixed stock to fill the report.
 
@@ -10,3 +10,3 @@
 3. Rank top 10–20 with the scoring model (consensus 20, trend 20, momentum 15, relative volume 15, relative strength 10, fundamentals 10, news/catalyst 10; each 0–100, avoid double-counting). Show score, frequency, breadth, bias, reason.
-4. Analyse permanent 5 + top candidates: technicals (prev close, latest price+timestamp, daily/weekly/monthly trend, EMA20/50/100/200, RSI14, MACD, VWAP only if intraday data exists, relative volume, 20-day avg volume, delivery % if available, support/resistance, pivots, breakout/breakdown, candlesticks, RS vs NIFTY and sector), fundamentals (latest quarter revenue/profit/EPS, YoY/QoQ, P/E vs industry, debt/equity, ROE/ROCE, promoter/institutional holding changes, governance, earnings date, announcements), news/catalysts with dates+links.
+4. Analyse top-ranked candidates from independent dynamic discovery with equivalent research depth (tradability/liquidity gates applied uniformly): technicals (prev close, latest price+timestamp, daily/weekly/monthly trend, EMA20/50/100/200, RSI14, MACD, VWAP only if intraday data exists, relative volume, 20-day avg volume, delivery % if available, support/resistance, pivots, breakout/breakdown, candlesticks, RS vs NIFTY and sector), fundamentals (latest quarter revenue/profit/EPS, YoY/QoQ, P/E vs industry, debt/equity, ROE/ROCE, promoter/institutional holding changes, governance, earnings date, announcements), news/catalysts with dates+links.
 5. Signals: STRONG BUY SETUP / BUY SETUP / SELL SETUP / HOLD / WAIT / AVOID with direction, intraday/swing, conditional entry zone, trigger confirmation, exact SL, T1, T2, R:R, holding period (swing 2–15 sessions), confidence 1–10, setup score 0–100, evidence. Validate against EMA crossover, RSI momentum, MACD, volume breakout, VWAP, price action, S/R breakout, relative strength, pullback continuation, momentum swing; name strongest confirmations.
@@ -16,2 +16,2 @@
 
-Report format: A Market overview; B Scanner audit; C Scanner consensus table (Rank, Stock, Scanner Count, Category Breadth, Score, Bias); D Top stock analysis; E Permanent watchlist table (Stock, Trend, Scanner Count, Signal, Confidence — all five always); F Best opportunities (best 2–5, best intraday, best swing, strongest bullish/bearish, avoid, monitor); G Actionable plan table (Stock, Entry, SL, T1, T2, R:R, Quantity); H Final verdict (bias, risk level, best opportunities, confirmations needed after 09:15, invalidation, trade or stay in cash). Educational analysis, not personalised financial advice; manual execution only.
+Report format: A Market overview; B Scanner audit; C Scanner consensus table (Rank, Stock, Scanner Count, Category Breadth, Score, Bias); D Top stock analysis; E Candidate universe, tradable/excluded with reasons, data quality/source coverage (every displayed stock traceable to source + timestamp); F Best opportunities/setups from ranked candidates only (best 2–5, best intraday, best swing, strongest bullish/bearish, avoid; NO QUALIFYING SETUP if none); G Actionable plan table (Stock, Entry, SL, T1, T2, R:R, Quantity); H Final verdict (bias, risk level, best opportunities, confirmations needed after 09:15, invalidation, trade or stay in cash), intraday changes/alerts, open paper positions if any. Educational analysis, not personalised financial advice; manual execution only.
```

## intraday-market-monitor — BEFORE body
```
Intraday live MARKET-WIDE analysis for the user's stock intelligence system (requested 20 Dec 2026, configurable). Scope is the full market, NOT only the 5 watchlist/common stocks — the watchlist is always included inside the market analysis.

FIRST, cheap guard checks — if any fails, finish immediately with no message to the user and no data fetching:
1. Read ~/workspace/stock-intelligence/config/intraday.yaml. If enabled is false, stop silently.
2. Current time in Asia/Kolkata must be Mon–Fri between market_open+first_check_after_open_minutes and market_close (default 09:20–15:30 IST). Outside that window, stop silently.
3. Check NSE holiday calendar for today (cache under ~/workspace/stock-intelligence/data/, refresh weekly; if unavailable, use weekday + fresh-quote existence, note uncertainty only if reporting). On a holiday, stop silently. Known: Mon 21 Dec 2026 is a normal trading day; Fri 25 Dec 2026 is closed for Christmas (NSE circular NSE/FAOP/71777).

If market is live, analyse the MARKET every tick (config-driven):
- Indices: NIFTY 50, BANK NIFTY, NIFTY MIDCAP 100, NIFTY SMALLCAP 100, India VIX — level, % change, intraday trend vs VWAP/opening range, support/resistance proximity.
- Breadth: advance/decline, breadth flip vs previous tick, % of NIFTY 200 above VWAP/day-open where data allows.
- Sectors: leaders/laggards, rotation vs previous tick and vs day open.
- Top movers: top gainers/losers and volume shockers, NIFTY 200/liquidity filtered (overlay from the system filters; flag illiquid/penny movers separately, never headline them as opportunities).
- Scanner consensus: refresh intraday scanners (SC01/SC03-style) every tick; refresh full 20-scanner consensus at config cadence (default every 30 min). Detect new entrants to consensus/top ranks, stocks rising/falling in rank, category-breadth changes. Use config/scanners.yaml exact URLs; public pages/exports only.
- Regime: classify strongly/moderately bullish, sideways, moderately/strongly bearish from indices+breadth+sectors+VIX; alert on regime change with evidence.
- Global cues (GIFT NIFTY, USDINR, crude, gold) only if materially moved since last tick.
- Watchlist + tracked symbols: permanent GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO plus top consensus from today's pre-market report, capped at config max_tracked_symbols. Levels from today's report/prediction log (label stale if using an older report). Detect state changes vs ~/workspace/stock-intelligence/data/intraday-state.json: entry trigger, SL, T1/T2, VWAP reclaim/loss, ORB/breakdown, volume spike, extended/do-not-chase. Cooldown per config. Update state atomically; append events + regime snapshots to prediction log.

Delivery — the user chose digest_15_min on 20 Dec 2026 (config delivery.mode). Analysis still runs every 5-minute tick, but routine pulses are NOT sent every tick:
- Buffer each tick's routine snapshot/events in ~/workspace/stock-intelligence/data/intraday-digest-buffer.json (date-scoped; reset on a new trading day).
- Send ONE concise digest (max ~12 lines) only on ticks at approx 09:35, 09:50, 10:05, … every 15 minutes thereafter, plus a closing digest on the 15:30 tick. Each digest summarises the buffered window: time range, regime, indices, breadth, sector leaders/laggards, top movers/new consensus entrants, watchlist events, and the single most important action implication (trade/wait/avoid). Clear the buffer after sending; never resend a window already delivered.
- On non-digest ticks, send nothing routine. Urgent events only — entry trigger crossed, SL breached, T1/T2 reached, regime change — go immediately as a short alert (config event_alerts_immediate), respecting cooldown, and are also noted in the next digest without repeating the full alert.
- If config mode is changed to pulse_every_tick or material_change_only, follow that instead. No full Sections A–H report every tick; that remains the 08:30 pre-market report.

Data honesty: label every price/index with source, timestamp, delay (free Chartink ~5 min delayed; never tick-realtime claims). Respect rate limits — on 429/block stop that provider, do not evade, one failure notice per day max, continue with other sources and state what is missing. No login/signup/payment. No orders ever — manual execution, capital preservation, no chasing extended moves, quantity at 0.5–1% risk on ₹1–3 lakh for entry events.

Configurability: interval is set by this schedule; all other behaviour reads intraday.yaml fresh each run. If config interval differs from schedule cadence, note it in the next digest; do not edit schedules yourself. Keep each run short, finish within the interval, deduplicate against 08:30 report and one-off rechecks via state file.
```

## intraday-market-monitor — AFTER body (apply verbatim via cron.update body)
```
Intraday live MARKET-WIDE analysis for the user's stock intelligence system (requested 20 Dec 2026, configurable). Scope is the full market. NO hardcoded stock symbols or permanent list: candidates are discovered dynamically (scanner consensus, instrument master, approved providers) and monitoring is generated from top-ranked eligible candidates + open paper positions + authorised operational events.

FIRST, cheap guard checks — if any fails, finish immediately with no message to the user and no data fetching:
1. Read ~/workspace/stock-intelligence/config/intraday.yaml. If enabled is false, stop silently.
2. Current time in Asia/Kolkata must be Mon–Fri between market_open+first_check_after_open_minutes and market_close (default 09:20–15:30 IST). Outside that window, stop silently.
3. Check NSE holiday calendar for today (cache under ~/workspace/stock-intelligence/data/, refresh weekly; if unavailable, use weekday + fresh-quote existence, note uncertainty only if reporting). On a holiday, stop silently. Known: Mon 21 Dec 2026 is a normal trading day; Fri 25 Dec 2026 is closed for Christmas (NSE circular NSE/FAOP/71777).

If market is live, analyse the MARKET every tick (config-driven):
- Indices: NIFTY 50, BANK NIFTY, NIFTY MIDCAP 100, NIFTY SMALLCAP 100, India VIX — level, % change, intraday trend vs VWAP/opening range, support/resistance proximity.
- Breadth: advance/decline, breadth flip vs previous tick, % of NIFTY 200 above VWAP/day-open where data allows.
- Sectors: leaders/laggards, rotation vs previous tick and vs day open.
- Top movers: top gainers/losers and volume shockers, NIFTY 200/liquidity filtered (overlay from the system filters; flag illiquid/penny movers separately, never headline them as opportunities).
- Scanner consensus: refresh intraday scanners (SC01/SC03-style) every tick; refresh full 20-scanner consensus at config cadence (default every 30 min). Detect new entrants to consensus/top ranks, stocks rising/falling in rank, category-breadth changes. Use config/scanners.yaml exact URLs; public pages/exports only.
- Regime: classify strongly/moderately bullish, sideways, moderately/strongly bearish from indices+breadth+sectors+VIX; alert on regime change with evidence.
- Global cues (GIFT NIFTY, USDINR, crude, gold) only if materially moved since last tick.
- Dynamic tracked symbols: top-ranked eligible candidates from today's pre-market report and fresh scanner consensus, in rank order under config tracking.max_tracked_candidate_symbols; add new scanner entrants automatically; remove candidates when eligibility/tracking conditions fail; monitor open paper positions and authorised events separately under their own limits (config/monitoring.yaml) — they never displace ranked candidates. No manually configured ticker list may displace current opportunities. Levels from today's report/prediction log (label stale if using an older report). Detect state changes vs ~/workspace/stock-intelligence/data/intraday-state.json: entry trigger, SL, T1/T2, VWAP reclaim/loss, ORB/breakdown, volume spike, extended/do-not-chase. Cooldown per config. Update state atomically; append events + regime snapshots to prediction log.

Delivery — the user chose digest_15_min on 20 Dec 2026 (config delivery.mode). Analysis still runs every 5-minute tick, but routine pulses are NOT sent every tick:
- Buffer each tick's routine snapshot/events in ~/workspace/stock-intelligence/data/intraday-digest-buffer.json (date-scoped; reset on a new trading day).
- Send ONE concise digest (max ~12 lines) only on ticks at approx 09:35, 09:50, 10:05, … every 15 minutes thereafter, plus a closing digest on the 15:30 tick. Each digest summarises the buffered window: time range, regime, indices, breadth, sector leaders/laggards, top movers/new consensus entrants, candidate/position events, and the single most important action implication (trade/wait/avoid). Clear the buffer after sending; never resend a window already delivered.
- On non-digest ticks, send nothing routine. Urgent events only — entry trigger crossed, SL breached, T1/T2 reached, regime change — go immediately as a short alert (config event_alerts_immediate), respecting cooldown, and are also noted in the next digest without repeating the full alert.
- If config mode is changed to pulse_every_tick or material_change_only, follow that instead. No full Sections A–H report every tick; that remains the 08:30 pre-market report.

Data honesty: label every price/index with source, timestamp, delay (free Chartink ~5 min delayed; never tick-realtime claims). Respect rate limits — on 429/block stop that provider, do not evade, one failure notice per day max, continue with other sources and state what is missing. No login/signup/payment. No orders ever — manual execution, capital preservation, no chasing extended moves, quantity at 0.5–1% risk on ₹1–3 lakh for entry events.

Configurability: interval is set by this schedule; all other behaviour reads intraday.yaml fresh each run. If config interval differs from schedule cadence, note it in the next digest; do not edit schedules yourself. Keep each run short, finish within the interval, deduplicate against 08:30 report and one-off rechecks via state file.
```

## intraday-market-monitor — diff
```diff
--- 
+++ 
@@ -1,2 +1,2 @@
-Intraday live MARKET-WIDE analysis for the user's stock intelligence system (requested 20 Dec 2026, configurable). Scope is the full market, NOT only the 5 watchlist/common stocks — the watchlist is always included inside the market analysis.
+Intraday live MARKET-WIDE analysis for the user's stock intelligence system (requested 20 Dec 2026, configurable). Scope is the full market. NO hardcoded stock symbols or permanent list: candidates are discovered dynamically (scanner consensus, instrument master, approved providers) and monitoring is generated from top-ranked eligible candidates + open paper positions + authorised operational events.
 
@@ -15,3 +15,3 @@
 - Global cues (GIFT NIFTY, USDINR, crude, gold) only if materially moved since last tick.
-- Watchlist + tracked symbols: permanent GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO plus top consensus from today's pre-market report, capped at config max_tracked_symbols. Levels from today's report/prediction log (label stale if using an older report). Detect state changes vs ~/workspace/stock-intelligence/data/intraday-state.json: entry trigger, SL, T1/T2, VWAP reclaim/loss, ORB/breakdown, volume spike, extended/do-not-chase. Cooldown per config. Update state atomically; append events + regime snapshots to prediction log.
+- Dynamic tracked symbols: top-ranked eligible candidates from today's pre-market report and fresh scanner consensus, in rank order under config tracking.max_tracked_candidate_symbols; add new scanner entrants automatically; remove candidates when eligibility/tracking conditions fail; monitor open paper positions and authorised events separately under their own limits (config/monitoring.yaml) — they never displace ranked candidates. No manually configured ticker list may displace current opportunities. Levels from today's report/prediction log (label stale if using an older report). Detect state changes vs ~/workspace/stock-intelligence/data/intraday-state.json: entry trigger, SL, T1/T2, VWAP reclaim/loss, ORB/breakdown, volume spike, extended/do-not-chase. Cooldown per config. Update state atomically; append events + regime snapshots to prediction log.
 
@@ -19,3 +19,3 @@
 - Buffer each tick's routine snapshot/events in ~/workspace/stock-intelligence/data/intraday-digest-buffer.json (date-scoped; reset on a new trading day).
-- Send ONE concise digest (max ~12 lines) only on ticks at approx 09:35, 09:50, 10:05, … every 15 minutes thereafter, plus a closing digest on the 15:30 tick. Each digest summarises the buffered window: time range, regime, indices, breadth, sector leaders/laggards, top movers/new consensus entrants, watchlist events, and the single most important action implication (trade/wait/avoid). Clear the buffer after sending; never resend a window already delivered.
+- Send ONE concise digest (max ~12 lines) only on ticks at approx 09:35, 09:50, 10:05, … every 15 minutes thereafter, plus a closing digest on the 15:30 tick. Each digest summarises the buffered window: time range, regime, indices, breadth, sector leaders/laggards, top movers/new consensus entrants, candidate/position events, and the single most important action implication (trade/wait/avoid). Clear the buffer after sending; never resend a window already delivered.
 - On non-digest ticks, send nothing routine. Urgent events only — entry trigger crossed, SL breached, T1/T2 reached, regime change — go immediately as a short alert (config event_alerts_immediate), respecting cooldown, and are also noted in the next digest without repeating the full alert.
```

## One-off chartink-monday-levels-recheck (09:32 IST today)
Contains five symbols with levels derived from Fri 18 Dec scanner output — dated
operational context for a single user-requested recheck, not a production list.
Recommendation: leave to expire today, or parent replaces symbol/level text with
"read top common names + levels dynamically from common_stock_levels.csv".

