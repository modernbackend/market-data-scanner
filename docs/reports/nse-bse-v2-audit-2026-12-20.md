# META MUSE — NSE & BSE Market Intelligence Engine V2.0
## First-response audit & feasibility assessment — 20 Dec 2026 (IST)

**Verdict:** Feasible, incrementally. V2 is **not built**. The supplied ZIP is a
scaffold (34 files, ~311 lines of Python incl. tests, 7 unit tests — all pass
when run directly; pytest itself is not installed in this environment). The
existing V1 system in `stock-intelligence/` is the production
baseline and stays untouched until V2 passes regression + shadow mode.
Starter extracted for reference at `stock-intelligence-v2/`
(not wired into any schedule).

Status key: **IMPLEMENTED** (working in V1, tested) · **SCAFFOLDED** (starter
interface/config only) · **SPECIFIED** (in your prompt, no code) ·
**REQUIRES INTEGRATION** · **REQUIRES YOUR APPROVAL/ACCOUNT**.

---

## 1. Existing system audit (verified by inspection, 20 Dec 2026)

- **Repo:** `stock-intelligence/` — Python, ~1,147 lines across
  config/ingest/aggregate/filters/indicators/ranking/signals/risk/report/
  tracking/backtest/storage/cli. **Not a git repository** (no version history —
  fix in Phase 0). Deps: pandas, numpy, PyYAML only.
- **Tests:** 8/8 smoke tests pass today (scanner config shape, broken/reserve
  exclusion, low-weight aggregation, liquidity overlay, sample pipeline,
  R:R gate, no-lookahead backtest, indicators/sizing).
- **Scanners:** 20 active in your exact category mix (EMA 3, RSI 3, volume 3,
  price breakout 3, swing 2, reversal 2, intraday 2, RS 2); SC02 disabled
  (logically broken — same close below *and* above VWAP), SC04 reserve,
  SC20 at 0.25 weight. Evidence recorded per scanner in config.
- **Research findings preserved:** 5 EMA Short rejected; SC01 ORB (SL-only/EOD
  exit) and SC08 swing are paper-trade candidates only; swing scanners
  underperformed NIFTY 200 buy-and-hold 2023–2026; popularity ≠ profitability.
- **Schedules (live, do not duplicate):**
  - `daily-pre-market-stock-report` — Mon–Fri 08:30 IST, Sections A–H,
    delivers to your WhatsApp chat. First run Mon 21 Dec 2026.
  - `intraday-market-monitor` — every 5 min, guard-window 09:20–15:30 IST
    Mon–Fri, holiday-aware, 15-min digest + immediate urgent alerts,
    30-min per-symbol/event cooldown. Config in `config/intraday.yaml`.
  - `chartink-monday-levels-recheck` — one-off Mon 21 Dec 09:32 IST.
- **Data reality today:** Chartink public pages/CSV export (~5-min delayed,
  no public API), research-step fundamentals/news with dated sources,
  cached OHLCV for indicators/backtests. No broker API connected.
  Delivery % and pledge % are known-weak secondary data.

## 2. Reusable as-is (IMPLEMENTED)

Scanner ingestion (CSV/paste) + dedup + category-breadth weighting ·
NIFTY 200 overlay + liquidity filters · indicators (EMA/RSI/MACD/VWAP/ATR/
pivots/RS) · ranking with coverage disclosure · conditional signals with
R:R + extension gates (WAIT/AVOID are valid outputs) · position sizing
(0.5–1% risk, exposure cap, ₹1/2/3L scenarios) · Sections A–H report
generator · prediction-vs-actual log + 30/60/90-day reviews · cost-aware
backtester (next-bar entry, stop-before-target, PIT-universe hook, IS/OOS,
regime splits) · SQLite/CSV storage · scanner audit doc · n8n workflow doc.

## 3. Missing components (SPECIFIED / SCAFFOLDED only)

Canonical instrument master (ISIN, NSE+BSE mapping, listing history) ·
broad-universe discovery beyond NIFTY 200 · broker data adapter (any) ·
exchange EOD/bhavcopy/delivery ingestion · market-regime engine as code
(starter has a 5-input toy classifier; V1 does regime in the research step) ·
sector rotation scoring · smart-money/delivery engine · news/catalyst
engine with dedup · early-trend discovery (EARLY WATCH / BREAKOUT
DEVELOPING / CONFIRMED TREND) · strategy lab modules (ORB variants,
momentum 20/55, pullback, VCP, VWAP reversion, sector leader — starter ORB
is a placeholder) · unified swing/intraday scores (V1 has one ranking) ·
portfolio-level risk (correlation, sector concentration, daily/weekly loss
limits) · ML research layer · PostgreSQL/Parquet store · EOD + weekly +
monthly reports · strategy register with promotion governance.

## 4. Data-source integration matrix

| Source | Tier | Access reality | Status |
|---|---|---|---|
| NSE / BSE official | 1 | Public reports/bhavcopy/announcements; formats change, some direct files 403; licensed feed for redistribution | REQUIRES INTEGRATION (EOD adapter) |
| Broker API (one) | 1 | See §5 | REQUIRES YOUR ACCOUNT |
| Chartink | 2 | No public API; public scanner pages + CSV export; premium ≈ realtime/alerts | IMPLEMENTED (export path) |
| TradingView | 2 | Manual chart validation / Pine prototyping; not a licensed data feed | Manual research step |
| Screener.in | 2 | Verify subscription + automated-use terms before any ingestion | REQUIRES INTEGRATION + terms check |
| Trendlyne / StockEdge | 2 | Verify API/export + redistribution terms | REQUIRES INTEGRATION + terms check |
| Moneycontrol | 3 | News research; no unauthorised scraping; prefer exchange filings | Research step |
| yfinance | 3 | Unofficial; supplementary daily history only, never intraday execution-grade | Available, restricted use |
| Investing/MarketsMojo/Barchart/Google Finance | 3 | Supplementary context; verify terms per source | Research step |

Rule kept: purpose-specific authority, both observations retained on
disagreement, no signal when a discrepancy affects the decision, delayed
and live prices never blended without timestamps.

## 5. API & subscription requirements (checked 20 Dec 2026)

- **Upstox API V3 — recommended primary candidate.** Trading + market-data
  APIs listed at ₹0; historical 1-min from Jan 2022, daily from 2000;
  WebSocket 2 connections (5 with Plus), up to 5,000 LTPC / 2,000 full-mode
  instruments; REST 50/sec, 500/min, 2,000/30 min. Data-only use needs no
  static IP (that binds API *orders*, which this system never places).
  Needs: your Upstox account + API app; token via secure vault.
- **Zerodha Kite Connect — alternative.** Personal plan free but **no live or
  historical data**; Connect plan ₹500/month per API key adds WebSocket
  (3 connections × 3,000 instruments) + historical candles (3 req/sec;
  quotes 1/sec). Daily token expiry (~06:00) adds an auth chore.
- **FYERS API — alternative.** Standard free: data APIs 5/sec, 50/min,
  5,000/day; WebSocket 100 symbols; intraday history last 1 year, daily
  5 years. Prime ₹499/month + GST raises limits (5,000 symbols, deep
  history). Standard's 100-symbol socket is too small for market-wide
  monitoring; Prime would be needed.
- **Chartink premium** (~₹780/mo at last audit) only if you want realtime
  scans/alerts; not required once a broker feed exists.
- One paid feed maximum, per your spec. No credentials in code/chat —
  secure vault only; order-placement endpoints stay unimplemented (ADR-004).

## 6. Recommended architecture

Modular monolith, evolving V1 in place (starter's ADR-001/002/003/004/005
all endorsed): provider-neutral adapters → validation/provenance →
instrument master → analytics (regime, sector, RS, delivery, early-trend) →
scanner consensus (existing) → strategy lab → backtest governance →
separate swing/intraday scoring → risk gates (trade + portfolio) → signals
(BUY CANDIDATE / WAIT / REJECT) → prediction tracking → reports/alerts.
Storage: SQLite now; PostgreSQL + Parquet only when broad-universe history
actually arrives (starter schema is a good draft — 12 tables). Redis/
FastAPI/Docker deferred until a real need appears; Muse schedules remain
the orchestrator (no parallel scheduler).

## 7. Development roadmap (incremental, shadow-mode first)

- **Phase 0 (P0, no approval needed):** git-init V1 + starter, snapshot
  configs/reports, baseline test record, implementation-status register.
- **Phase 1 (P0):** instrument master from NSE/BSE security files (ISIN,
  series, SME/suspended flags, effective dates) + eligibility gates;
  broad discovery universe, narrow tradable universe.
- **Phase 2 (P0, needs your broker choice):** one broker adapter
  (Upstox V3 recommended) + exchange EOD reconciliation + freshness gates.
- **Phase 3 (P1):** regime + sector rotation + RS engines as tested code;
  early-trend discovery categories with timestamped evidence.
- **Phase 4 (P1):** strategy lab — reproduce SC01 baseline first, then
  ORB 5/15/30, momentum 20/55, pullback, sector leader; VCP/VWAP last.
- **Phase 5 (P1):** backtest governance (walk-forward, PIT universe,
  corporate actions, rejected-strategy register incl. 5 EMA Short).
- **Phase 6 (P1):** unified swing/intraday scores calibrated on outcomes;
  portfolio risk engine.
- **Phase 7 (P2):** EOD/weekly/monthly reports; ML layer only after
  ≥1–2 quarters of clean prediction-outcome data (else it learns noise).
- Each phase: tests + regression vs V1 + shadow run before any schedule
  or report change. No phase silently changes ranking or risk gates.

## 8. Strategy research priorities

1. SC01 ORB variants (5/15/30-min, VWAP+volume+regime filters) — only
   candidate with positive evidence in two windows; paper-trade first.
2. SC08-style 52-week/55-day momentum breakout vs NIFTY 200 benchmark —
   must beat buy-and-hold risk-adjusted or stay rejected.
3. Trend pullback (20 EMA) and sector-leader momentum — plausible,
   untested here.
4. VCP, VWAP mean reversion, gap-and-go, NR7/inside-bar — research queue,
   inactive until backtested. 5 EMA Short stays in the rejected register.

## 9. Database schema proposal

Adopt starter schema with additions: `instruments` (+valid_from/to already
there), `source_observations`, `ohlcv_bars`, `corporate_actions`,
`fundamentals` (point-in-time `published_at`), `news_events`,
`scanner_signals`, `strategy_versions`, `backtest_runs`, `signals`,
`prediction_outcomes` (1/3/5/10/20/30/60/90-day horizons) — plus
`sector_snapshots`, `regime_snapshots`, `delivery_daily`, `bulk_block_deals`,
`paper_positions`, `system_jobs` (mirror of Muse schedules, not a second
scheduler). SQLite implementation of the same shapes first.

## 10. Testing & validation plan

Unit tests per module · regression: V1 smoke suite + golden sample
(18 Dec 2026 scanner file → known ranking) must stay green · backtest
hygiene: next-bar entry, stop-before-target, full Indian cost stack
(brokerage/STT/exchange/GST/SEBI/stamp/slippage), IS/OOS + walk-forward,
survivorship controls, benchmark-relative reporting · data tests: duplicate
bars, stale timestamps, source-disagreement flags, holiday calendar ·
shadow mode: V2 report generated alongside V1, diffed, not delivered,
until you approve cutover · paper-trading evidence before any strategy is
"approved for signal generation."

## 11. Automation impact assessment

**No schedule changes made or proposed for now.** Existing three jobs
(08:30 pre-market, 5-min intraday monitor w/ 15-min digest + urgent alerts,
21 Dec 09:32 recheck) keep running exactly as configured. Note your spec
says "15-minute digest" — that already matches delivery; analysis ticks
every 5 minutes per your 20 Dec instruction. New EOD/weekly/monthly jobs
only after Phase 7 testing, and only with your approval. One delivery
note: reports currently go to your WhatsApp chat (where you asked for
them); say the word if you want them here instead/as well.

## 12. Risks, dependencies, limitations — and decisions only you can make

**Conflicts between V2 spec and current V1 config (not silently changed):**
1. **R:R gate:** levels use Target 1 = 1.5R, but gate requires ≥2R to T1 —
   so most setups currently fail to WAIT. Decide: gate on T2, move T1 to
   2R, or lower gate to 1.5R with evidence.
2. **Universe:** V1 = NIFTY 200 tradable; V2 = discover across all NSE/BSE,
   trade narrow. Endorsed, but it changes report composition.
3. **Report Sections A–H:** V2 redefines every section (A=global … H=risk
   tracker) vs V1 (A=overview, B=scanner audit, C=consensus, D=top stocks,
   E=watchlist, F=opportunities, G=plan, H=verdict). Migration needs your OK.
4. **Risk defaults:** V1 = 0.75%/trade, max 5 positions; V2 = 0.5% default,
   max 4 positions, 1.5% daily loss limit. V2 is more conservative — adopt?
5. **Intraday scope:** config tracks up to 25 symbols (watchlist + consensus);
   earlier instruction said cap 15. Config currently wins.

**Hard limitations:** no live feed until you connect a broker account;
Chartink free data is delayed; delivery/insider data quality varies;
broad-universe intraday monitoring is only as good as the broker socket;
ML is premature without outcome history; nothing here is proven profitable
— SC01/SC08 remain paper-trade candidates; research output is not
personalised investment advice and never places orders.

**Dependencies:** your broker choice + account (Upstox recommended, ₹0 API);
optional Chartink/Screener/Trendlyne subscriptions (terms-checked first);
your decisions on the five conflicts above.

---
*Prepared 20 Dec 2026. Existing functionality and schedules preserved.
Next step on your word: Phase 0 + Phase 1 (no account or payment needed),
in parallel with your broker decision for Phase 2.*
