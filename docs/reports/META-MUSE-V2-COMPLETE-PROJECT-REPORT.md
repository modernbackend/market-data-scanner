# Meta Muse — NSE/BSE Market Intelligence Engine V2
## Complete project report · 21 Dec 2026

> Research and signals only. Manual execution. This system never places
> orders, never connects to a broker account without explicit approval,
> and never fabricates market data. Nothing in this report claims
> profitability or production readiness without evidence; statuses are
> labelled SPECIFIED / SCAFFOLDED / IMPLEMENTED / TESTED / INTEGRATED /
> PRODUCTION VERIFIED / BLOCKED throughout.

## A. Executive summary

Meta Muse is a personal Indian-equity market-intelligence system: it
discovers stocks across the NSE/BSE universe, ranks them with
evidence-weighted scoring, generates conditional intraday/swing setups
with risk-managed sizing for ₹1–3 lakh capital, and tracks every
prediction against outcomes. **V1** (20-scanner Chartink consensus
pipeline) is the production baseline feeding a weekday 08:30 IST
pre-market report and a 5-minute intraday monitor. **V2** adds, in
isolated shadow mode: an ISIN-canonical instrument master, a
provider-neutral data foundation with official exchange EOD ingestion,
and regime / sector-rotation / relative-strength analytics.
Current maturity: V1 TESTED and schedule-INTEGRATED (first live runs
21 Dec 2026, not yet PRODUCTION VERIFIED); V2 Phases 1–3 TESTED,
SHADOW_ONLY, broker BLOCKED/deferred. No strategy is proven profitable
after costs; the two paper-trade candidates are SC01 (ORB) and SC08
(swing breakout).

## B. Project objectives

1. Market-wide discovery across all eligible NSE+BSE equities (broad
   discovery, narrow tradable universe), not only NIFTY 200.
2. Early trend identification before widely recognised momentum.
3. Sector rotation and relative-strength leadership analytics.
4. Intraday and swing research with statistically validated strategies
   only (backtest → paper trade → signals).
5. Capital preservation first: risk gates, no forced BUY/SELL,
   "no trade" is a valid output.
6. Full provenance: every number traceable to a source observation
   with timestamp and quality status.

Operating principle: DATA FIRST · EVIDENCE SECOND · BACKTEST THIRD ·
RISK CONTROL ALWAYS · SIGNALS ONLY WHEN CONDITIONS ARE MET.

## C. Architecture

```mermaid
flowchart TD
    subgraph Sources
      CH[Chartink public scanners<br/>CSV export/paste]
      BSE[BSE official UDiFF bhavcopy]
      NSE[NSE official files<br/>403: manual only]
      BR[Broker API<br/>BLOCKED/deferred]
    end
    CH --> V1[V1 pipeline: ingest → consensus<br/>→ filters → ranking → signals<br/>→ risk → Sections A-H report]
    BSE --> DS[Phase 2 data foundation<br/>parsers, quality, reconciliation]
    NSE -.manual file.-> DS
    BR -.interface+mock only.-> DS
    IM[Phase 1 instrument master<br/>ISIN canonical] --> DS
    DS --> DB[(SQLite market store<br/>bars, runs, quality, provenance)]
    DB --> AN[Phase 3 analytics SHADOW_ONLY<br/>regime · sector · relative strength]
    AN --> SR[Shadow daily report<br/>reports/phase3/]
    V1 --> SCH[Muse schedules<br/>08:30 report · 5-min monitor]
    V1 --> PT[Prediction tracking<br/>30/60/90-day reviews]
```

Modules (`src/stock_intel/`): V1 — `ingest, aggregate, filters,
indicators, ranking, signals, risk, report, tracking, backtest,
storage, config, cli`. V2 — `instruments` (Phase 1), `market_data,
eod, market_store` (Phase 2), `analytics/{regime, sector_rotation,
relative_strength, snapshot, common}` (Phase 3). Persistence: SQLite
only (no PostgreSQL/Redis; Parquet not justified at ~5k bars/day).
Integration boundary: V2 modules never write into V1 ranking, risk,
report or schedule paths; verified by `git diff` each phase.

## D. Phase 0 — baselines

Git initialised for V1 (`6319e43`) and the V2 starter scaffold
(`ecffbc1`); baseline snapshot with SHA-256 hashes at
`baseline/2026-12-20/`; implementation-status register created;
baseline tests recorded (V1 smoke 8/8, starter 7/7). Preservation
controls: config/live-path byte-identity checks after every phase.

## E. Phase 1 — instrument master (`23d007a`, TESTED)

ISIN is canonical identity; NSE+BSE rows for one ISIN merge into one
instrument with both listings. Missing ISINs flagged, never invented,
never tradable; symbol collisions flagged and excluded. Eligibility
gates (SME, trade-to-trade/surveillance, ETF/MF units, debt, REIT/InvIT,
rights, suspended, <252-day history) separate discovery vs tradable
universes. Effective-date SQLite history detects symbol changes and
delistings without deleting rows. NSE seed (official `EQUITY_L.csv`,
one polite fetch, HTTP 200): 2,658 instruments, 2,090 tradable-flagged,
NIFTY 200 coverage 200/200, watchlist 5/5 present. Tests 10/10.
Phase 3 extends the master with BSE listings (see §G).

## F. Phase 2 — data foundation (`548dd88`, TESTED, broker BLOCKED)

Provider-neutral interfaces (`MarketDataProvider`,
`ExchangeDataProvider`, `BrokerDataProvider` interface-only with
disconnected/mock implementations), provenance/status model
(VERIFIED/SECONDARY/UNVERIFIED/STALE/UNAVAILABLE/DISCREPANCY),
NSE/BSE EOD parsers (UDiFF + legacy, delivery columns when present),
quarantine instead of silent repair, cross-exchange reconciliation,
7-table SQLite store with idempotent upserts, raw-file retention by
hash, failed/blocked run logging, point-in-time reads. Real seed:
official BSE bhavcopy 18 Dec 2026, 5,126 bars, 0 quarantined, 2,473
ISINs matching the NSE master. NSE bhavcopy fetch: HTTP 403 on a
single polite request — provider stopped, MANUAL_REQUIRED. Broker
capability matrix + deferred-selection ADR; no connection, no
credentials, no order endpoints. Tests 11/11; V1 8/8, Phase 1 10/10.

## G. Phase 3 — backfill + analytics engines (SHADOW_ONLY)

Step 0 backfill (details: `docs/reports/phase3-historical-data-backfill.md`):
**259 BSE sessions** (2025-12-01 → 2026-12-18), **1,279,952 bars**,
8,855 instrument identities, 4 quarantined bars, raw files + SHA-256
retained, idempotent ingestion; 16 weekday holidays recorded
missing, retrieval stopped after five tail timeouts
(2025-11-24…28) instead of retrying aggressively. NSE equity:
MANUAL_REQUIRED (403). Index/sector history: UNAVAILABLE (single
official `ind_close_all` check → HTTP 403, provider stopped; no
unofficial substitution). BSE listings merged into the master:
5,311 instruments, 2,473 dual-listed, SME 406 / T2T 503 / ETF-MF 696 /
debt 48 / REIT-InvIT 18, tradable still 2,090.

Engines (all SHADOW_ONLY, methodology-versioned, no-look-ahead,
deterministic replay): regime (`regime-v1.0`) composite
trend/breadth/momentum/volatility with derived confidence;
sector rotation (`sector-rotation-v1.0`) weighted scoring —
**real output UNAVAILABLE** without sector index/membership data,
fixture-tested only; relative strength (`relative-strength-v1.0`)
RS pp at 1w–12m vs an explicitly labelled BSE A/B equal-weight
proxy benchmark (unadjusted, winsorised ±20%, never called NIFTY).
Unified snapshot persisted to analytics SQLite tables and rendered
to `reports/phase3/daily-market-intelligence.md` (A–J).

Shadow result at 18 Dec 2026: regime **SIDEWAYS**, confidence 0.728,
composite 46.84 (trend 42.94, breadth 36.84, momentum 40.42,
volatility-calm ~73; India VIX missing, coverage otherwise full).
Breadth weak: 32.6% above 50 EMA, adv/dec 0.82, new highs 85 vs
lows 150 (258-session window). Proxy returns (corrected Phase 3.1): 3m −2.74%, 12m +4.02%
(Phase 3 docs originally quoted −2.66%/+2.85% — stale, see reconciliation). RS universe 2,454 evaluated, 830 liquidity-eligible;
top confirmed leaders RATNAVEER, SETL, ARIS, SYNCOMF, AEROPLANE
(scores ~97.5–97.9 — score saturation at the top is a known
calibration limitation). These are research labels on unadjusted
BSE-only data, not trade signals.


## G2. Phase 3.1 — validation, calibration, skill adaptation (SHADOW_ONLY)
Data counts reconciled (four different universes, no missing data);
corporate actions UNADJUSTED with 41 strong suspect events flagged;
official benchmarks/sector data UNAVAILABLE, proxy validated as
breadth-like gauge only; RS robust-MAD v2.0-candidate shadow-parallel
(v1.0 default preserved); leader v2.0-candidate, WEAK most reliable
label; Day Trader skill (MIT verified) concepts independently
implemented India-native (scanner/entry/exit/Time Machine/risk/sizer/
news/alerts/fundamentals), broker+Pelosi excluded; watchlist
governance bias found and fixed separately (`3ff0516`). Details:
phase3.1-validation-report.md and companions. Tests: modules 15/15,
RS 9/9, CA 5/5, governance 10/10, all prior suites green.

## H. Market-data source matrix

| Source | Tier | Role | Access reality | Status |
|---|---|---|---|---|
| BSE official | 1 | EOD bhavcopy (UDiFF) | Public file per trading day; polite sequential fetch works | INTEGRATED (data layer, shadow) |
| NSE official | 1 | Equity master; bhavcopy; index files | `EQUITY_L.csv` HTTP 200; bhavcopy + `ind_close_all` HTTP 403 | Master TESTED; EOD/index MANUAL_REQUIRED |
| Broker API (Upstox/Kite/FYERS) | 1 | Intraday/live/history | Needs user account; see capability matrix | BLOCKED (deferred) |
| Chartink | 2 | Scanner discovery | No public API; public pages + CSV export, ~5-min delayed free | INTEGRATED (V1) |
| TradingView | 2 | Chart validation/Pine | Manual; not a licensed feed | Manual research |
| Screener.in / Trendlyne / StockEdge | 2 | Fundamentals/quality | Verify subscription + automated-use terms first | SPECIFIED |
| Moneycontrol | 3 | News/catalysts | No unauthorised scraping; filings first | Research step |
| Yahoo Finance/yfinance | 3 | Supplementary history | Unofficial; never intraday execution-grade; not silently substituted | Restricted; unused in Phase 3 |

Licensing: exchange/broker data is for personal research use;
redistribution (including raw files in a public repo) is excluded —
provenance is preserved via hashes and retrieval records instead.
Authority is purpose-specific; disagreements are retained and flagged,
never averaged away.

## I. Existing V1 production system

20 active scanners (EMA 3, RSI 3, volume 3, price breakout 3, swing 2,
reversal 2, intraday 2, relative strength 2; SC02 disabled as logically
broken, SC04 reserve, SC20 weight 0.25). Category-breadth consensus
(independent methods > correlated duplicates), NIFTY 200 + liquidity
overlay (tradable rows always above flagged rows, never silently
dropped), ranking (consensus 20/trend 20/momentum 15/relative volume
15/RS 10/fundamentals 10/news 10, coverage printed), conditional
signals with R:R and extension gates, sizing at 0.75% risk/trade
(configurable 0.5–1%), max 5 positions, Sections A–H report,
prediction-vs-actual log with 30/60/90-day reviews, cost-aware
backtester (next-bar entry, stop-before-target, IS/OOS, regime
splits). Schedules: Mon–Fri 08:30 IST pre-market report; intraday
monitor every 5 min 09:20–15:30 IST with 15-min digest + immediate
urgent alerts; one-off levels recheck. Known open conflict: Target 1
at 1.5R vs ≥2R gate — preserved, not silently resolved.

## J. Strategy research register

| Strategy | Status | Evidence |
|---|---|---|
| Instagram 5 EMA Short | **REJECTED** | Full backtest May 2024–Jun 2026, 218 F&O stocks, full costs: loses heavily after costs and before brokerage. In rejected register; reintroduction needs materially different, independently tested logic. |
| SC01 ORB (intraday, SL-only/EOD exit) | PAPER-TRADE candidate | +₹46,787 (Jan–Jun 2026), +₹1,00,234 (Sep–Dec 2026) after full costs; fixed 1R/2R targets lost. Not proven; no live capital on this evidence alone. |
| SC08 52-week breakout (swing) | PAPER-TRADE candidate | +37.1% 2023–2026, CAGR 8.3%, max DD −10.2%, positive both halves — but underperformed NIFTY 200 buy-and-hold (+51.8%). |
| SC03 / SC04 | Secondary / reserve | SC03 positive both windows (EOD exit); SC04 sign-flipped, duplicate methodology. |
| SC11–SC22 (audited additions) | RESEARCH | No independently verifiable backtest evidence (pass-count history only); consensus breadth only. |
| ORB variants, momentum 20/55, pullback, VCP, VWAP reversion, sector leader, gap-and-go, NR7/inside-bar | SPECIFIED queue | Phase 4 strategy lab; inactive until backtested with walk-forward + paper evidence. |

Scanner popularity is never treated as profitability evidence.

## K. Risk and governance

Per-trade risk 0.75% default (V1; V2 spec proposes 0.5% — decision
pending), max 5 concurrent positions (V2 proposes 4), exposure caps,
liquidity/extension/R:R gates, WAIT/AVOID as first-class outputs.
Portfolio-level risk (correlation, sector concentration, daily/weekly
loss limits) is SPECIFIED for Phase 6. Strategy promotion:
RESEARCH → BACKTESTING → OUT-OF-SAMPLE → PAPER TRADING → APPROVED FOR
SIGNAL GENERATION, with SUSPENDED/REJECTED exits; a profitable
backtest alone never approves a strategy. Data-quality governance:
quarantine, discrepancy flags, freshness labels, no silent adjustment,
no blending delayed with live prices. Signals are research output,
not personalised investment advice; execution is always manual.

## L. Implementation-status register

Authoritative copy: `docs/implementation-status-register.md`
(updated each phase). Summary at Phase 3: V1 pipeline TESTED +
schedule-INTEGRATED; instrument master TESTED; provider interfaces /
BSE EOD / quality / SQLite TESTED; NSE EOD parser IMPLEMENTED with
fetch BLOCKED; regime + RS engines TESTED (shadow, proxy benchmark);
sector engine TESTED on fixtures with real output UNAVAILABLE;
broker BLOCKED; strategy lab / unified scores / portfolio risk / ML
SPECIFIED. Nothing is PRODUCTION VERIFIED yet — that requires shadow
validation plus explicit user approval.

## M. Test evidence

All suites run without pytest (not installed in the runtime):
`PYTHONPATH=src python3 tests/test_smoke.py` (V1, 8/8),
`tests/test_instruments.py` (Phase 1, 10/10),
`tests/test_phase2_data.py` (Phase 2, 11/11),
`tests/test_phase3_analytics.py` (Phase 3, 8/8).
Starter scaffold suite 7/7 run directly. Baselines re-run before and
after each phase; results recorded in each delivery report.
Phase 3 after-state: V1 8/8, Phase 1 10/10, Phase 2 11/11, Phase 3 8/8, starter 7/7 — all PASS (21 Dec 2026).

## N. Git history

- `6319e43729b87e0b2113abb96e402e5e5daab7d6` — Phase 0 V1 baseline
- `ecffbc1` — V2 starter baseline (separate scaffold repo)
- `23d007ac9d0281e689915454035780852c9d0d51` — Phase 1 instrument master
- `548dd883101fa4005db7c61085a72892ab260f16` — Phase 2 data foundation
- `c133cc3c45f615df14c8bdcef4a02b7822e3a5fc` — Phase 3 backfill + shadow analytics + docs

## O. Outstanding dependencies

1. NSE equity + index/sector history (HTTP 403): manual files or
   broker history after selection. Blocks real benchmark/sector work.
2. Corporate actions + delivery data: not ingested; prices UNADJUSTED.
3. Broker selection (deferred): blocks intraday/live data.
4. Five audit conflicts awaiting user decisions: 1.5R/2R gate, broad
   universe in live reports, V2 Sections A–H, risk defaults
   (0.5%/4 vs 0.75%/5), intraday tracking cap (15 vs 25).
5. Sector constituent membership (point-in-time): no source yet.
6. Fundamentals/news engines: terms-checked subscriptions required.

## P. Future roadmap

- Phase 4: strategy research lab + backtesting (SC01 baseline
  reproduction first; ORB variants, momentum, pullback, sector leader).
- Phase 5: strategy governance (walk-forward, PIT universe, rejected
  register enforcement, paper-trading evidence).
- Phase 6: unified swing/intraday scoring calibrated on outcomes;
  portfolio-level risk engine.
- Phase 7: ML research layer (only after sufficient clean
  prediction-outcome history), EOD/weekly/monthly reporting.
Each phase: shadow mode + regression + approval before any live change.

## Q. Operational runbook

```bash
cd stock-intelligence
python3 -m pip install -r requirements.txt   # pandas, numpy, PyYAML
export PYTHONPATH=src
python3 tests/test_smoke.py                  # V1 regression
python3 tests/test_instruments.py            # Phase 1
python3 tests/test_phase2_data.py            # Phase 2
python3 tests/test_phase3_analytics.py       # Phase 3
python3 -m stock_intel.cli sample            # V1 sample pipeline
python3 -m stock_intel.cli instruments --nse data/instruments/raw/EQUITY_L_2026-12-20.csv --as-of 2026-12-20
python3 -m stock_intel.cli eod-ingest --exchange BSE --file <bhavcopy.csv>
python3 -m stock_intel.cli eod-ingest --exchange NSE --file <manual-bhavcopy.csv.zip>
python3 -m stock_intel.cli eod-coverage
python3 -m stock_intel.cli analytics-shadow --as-of 2026-12-18
```

Troubleshooting: HTTP 403/429 from an exchange = stop that provider,
log the blocked run (`eod-record-failure`), use manual file ingestion;
never evade. Missing columns in a file = parser raises with the column
list; check format (UDiFF vs legacy). Empty shadow report sections =
check `eod-coverage` first; UNAVAILABLE is an honest state, not a bug.
Schedules are managed outside this repo (Muse cron); the repo never
creates or modifies them.

## R. Final maturity assessment

- **Working + tested:** V1 scanner pipeline; instrument master;
  BSE EOD ingestion/quality/SQLite; regime + RS engines on real BSE
  history vs labelled proxy; sector engine on fixtures.
- **Shadow-only:** all Phase 3 analytics output; broad discovery
  universe; unified snapshot/report.
- **Blocked:** broker integration (deferred by user); NSE automated
  EOD/index fetch (HTTP 403).
- **Not implemented:** strategy lab, unified scores, portfolio risk,
  ML, news/fundamental engines, EOD/weekly reports, adjusted prices.
- **Production verified:** nothing yet. V1 is schedule-integrated
  with first live runs 21 Dec 2026; promotion requires observed
  live behaviour + user approval.
- **Profitability:** unproven. SC01/SC08 are paper-trade candidates;
  swing scanners underperformed buy-and-hold; 5 EMA Short rejected.

## Addendum 21 Dec 2026 — dynamic-universe governance
Monitoring coverage superseded: no hardcoded stock symbols in production logic/config/prompts/reports; candidates only from dynamic sources; monitoring generated from candidates/positions/events. See `docs/reports/hardcoded-symbol-audit.md` and `docs/reports/dynamic-universe-governance-report.md`. Historical watchlist references above are retained as history, not production configuration.

Governance PR #2 was merged 21 Dec 2026 (main `2e251f6`): broad eligible NSE/BSE discovery, NIFTY 200 benchmark/liquidity/quality overlay only (no membership gate, no ranking bonus), uniform eligibility gates, F&O separate, Section E hard exclusions vs data-quality warnings. Phase 3.1 (PR #3) remains shadow/research only, unmerged, reconciled onto the new main so its diff is Phase 3.1 changes only.
