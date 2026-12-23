# Indian Stock Intelligence & Signal System

Data-driven stock discovery + conditional signal generation for the user:
NSE/BSE broad eligible-equity discovery (NIFTY 200 = benchmark/liquidity/quality overlay only, not a membership gate), intraday + swing, ₹1–3 lakh capital, **manual
execution only — this system never places orders**, moderate risk, capital
preservation first. **No hardcoded stock symbols anywhere** in production
logic, config, prompts or reports: candidates are discovered dynamically
only (Chartink 20-scanner consensus, NSE/BSE instrument master, approved
providers); no permanent/favourite/pinned list exists and no stock gets
preference because of its symbol (see Governance). Weekday 08:30 IST pre-market report
(scheduled separately via Muse; see Deployment).

Educational research tooling, not personalised investment advice. Scanner
frequency does not guarantee profitability; every setup must survive the
prediction-vs-actual log and out-of-sample backtests before being trusted.

## Governance — dynamic universes, no hardcoded symbols

Five concepts, all dynamic (21 Dec 2026; supersedes monitoring coverage —
RCA history: `docs/reports/watchlist-governance-rca.md`, audit:
`docs/reports/hardcoded-symbol-audit.md`):

- **Instrument universe** — eligible NSE/BSE instruments from the
  instrument master, by metadata attributes.
- **Discovery universe** — symbols returned by scanners/approved
  discovery tools this run; the only source of candidates.
- **Tradable universe** — discoveries passing uniform liquidity/price/
  history/suspension/data-quality gates. NIFTY 200 membership is an
  overlay attribute only (no gate, no ranking bonus); F&O eligibility
  is separate.
- **Candidate universe** — ranked tradable discoveries in rank order;
  only these are eligible for strategy evaluation/signals.
- **Monitoring universe** — generated each run from top-ranked candidates
  + open paper positions + authorised events (`config/monitoring.yaml`
  holds limits/rules only, never symbols). New entrants are added,
  ineligible/removed candidates dropped; nothing is reintroduced by a
  fallback list. Reports are data-driven with source+timestamp per stock;
  NO QUALIFYING SETUP when nothing qualifies.

## Architecture

```mermaid
flowchart TD
    A[Chartink public scanners<br/>CSV export / manual paste / polite public fetch] --> B[ingest.py<br/>normalise + dedup]
    C[Market data<br/>broker API / NSE-BSE published / cached OHLCV] --> D[indicators.py<br/>EMA RSI MACD VWAP ATR pivots RS]
    E[Research step<br/>fundamentals + dated news, human/Muse] --> F[ranking.py<br/>consensus20 trend20 momentum15<br/>relvol15 RS10 fund10 news10]
    B --> G[aggregate.py<br/>frequency + category breadth]
    G --> H[filters.py<br/>uniform eligibility gates<br/>+ NIFTY 200 overlay]
    H --> F
    D --> F
    F --> I[signals.py<br/>conditional entry/trigger/SL/T1/T2<br/>R:R gate, WAIT/AVOID allowed]
    I --> J[risk.py<br/>0.5–1% risk sizing, exposure cap]
    J --> K[report.py<br/>Sections A–H markdown]
    I --> L[tracking.py<br/>prediction-vs-actual log<br/>30/60/90-day reviews]
    M[backtest.py<br/>PIT universe, no lookahead,<br/>costs, IS/OOS, regimes] --> F
    K --> N[Delivery: Muse chat / email / Telegram<br/>manual execution by the user]
```

ASCII version:

```
Chartink exports/paste ─> ingest ─> aggregate ─> filters ─┐
OHLCV data ─────────────> indicators ─────────────────────┼─> ranking ─> signals ─> risk ─> report A–H
Fundamentals/news (research step, sourced) ───────────────┘        │
                                              prediction log <─────┘   backtest ─> evidence weights
```

## Quick start

```bash
cd ~/workspace/stock-intelligence
python3 -m pip install -r requirements.lock
python3 -m pip install --no-deps --no-build-isolation -e .  # editable install required

stock-intel sample                            # installed console entry point
python -m pytest -q                           # pytest suite
PYTHONPATH=src python3 tests/test_smoke.py    # legacy direct-script compatibility
python scripts/audit_hardcoded_symbols.py     # governance audit
stock-intel performance                       # prediction-vs-actual summary
```

Daily flow (manual/scheduled):

```bash
# 1. Export each scanner's CSV from its public Chartink page (Copy/CSV button),
#    or paste symbol lists into a text file:  SC01: SYM1, SYM2, ...
python3 -m stock_intel.cli ingest-export --file SC05.csv --scanner SC05 --date 2026-12-22
python3 -m stock_intel.cli ingest-paste  --file paste.txt --date 2026-12-22
# 2. Generate the report (levels file optional; signals logged automatically)
python3 -m stock_intel.cli report --date 2026-12-22 \
    --results data/results-2026-12-22.csv --levels path/to/levels.csv
```

## Configuration — scanners (audited set, 20 Dec 2026)

Everything scanner-related lives in **one file**: `config/scanners.yaml`.
Append an entry (unique id, exact URL, category, timeframe, segment,
direction, enabled, signal_eligible, status, weight, loves, audit/snapshot
dates, snapshot count, conditions summary, flags, notes, backtest_evidence)
and it joins aggregation/ranking/reporting with no code change. Profile,
weights, risk and filters live in `config/profile.yaml`. Never invent URLs
or performance; only add scanners actually opened and transcribed.

**Active set = 20 enabled scanners** (audit: `docs/scanner-audit-2026-12-20.md`,
snapshot session Fri 18 Dec 2026): EMA/trend 3 (SC06, SC11, SC12),
RSI/momentum 3 (SC09, SC10, SC13), volume breakout 3 (SC08, SC14, SC15),
price breakout 3 (SC05, SC07, SC16), swing 2 (SC17, SC18),
reversal/pullback 2 (SC19, SC20), intraday momentum 2 (SC01, SC03),
relative strength 2 (SC21, SC22).

Retained but **disabled** (history/evidence, never signals): **SC02 broken**
(same close must be both below and above VWAP) and **SC04 reserve**
(duplicate VWAP/EMA intraday methodology; intraday quota is 2). **SC20**
(Bollinger reversal, 1 love, 1 illiquid snapshot result) is the weakest
active scanner — enabled only as a methodology reference at low consensus
weight 0.25. Other standing flags: SC01 bidirectional (resolve direction
per stock), SC07/SC11–SC22 mostly broad cash segment despite names
(universe/liquidity overlay essential), SC09 bullish despite its slug,
SC13 overbought by construction, SC21 far too broad raw (291 snapshot
results), SC22's "RS Rating" is weighted momentum excluding large caps.
"Loves" counts in config are popularity only, never performance evidence;
no scanner page showed profitability backtest statistics (pass-count
history only). Seed-10 exact conditions:
`~/workspace/chartink-scanners/scanner-conditions.md`; seed-10 backtests:
`~/workspace/your_files/chartink-scanners-analysis.md`.

## Data sources — honest reality

| Source | What you get | Access reality |
|---|---|---|
| **Chartink** | Public scanner pages, Copy/CSV/Excel export, ~5-min delayed free data | **No public API was found at audit (20 Dec 2026).** Premium adds realtime data/alerts (~₹780/mo then). No login automation, no credential use, no bypassing access controls. Optional polite public-page fetch exists in `ingest.py` (slow, unauthenticated, fails loudly, stops on 403/429) — **manual CSV export from the public page is the sanctioned, reliable path.** Saving scans/alerts/realtime needs a Chartink account/premium (the user's decision, not automated here). |
| **Broker / market-data APIs** (optional upgrade) | Intraday + historical OHLCV, quotes | e.g. Upstox, Zerodha Kite Connect, Dhan, Fyers — each needs the user's own account, API keys via secure vault, and their rate limits respected (stop provider scope on 429). Not required for the core pipeline; cached daily data already powers indicators/backtests. |
| **NSE/BSE published data** | Bhavcopy EOD, delivery %, corporate announcements, FII/DII, holiday calendar | Public downloads; formats/URLs change and direct CSVs sometimes 403 — treat fetch failures as reportable gaps, never fabricate. Delivery % currently comes from secondary NSE-EOD reproductions; verify against NSE bhavcopy before relying on it. |
| **Yahoo Finance / yfinance** (Phase A, opt-in) | Historical/intraday OHLCV, delayed quotes, NIFTY 50 benchmark (`^NSEI`) | **Tier-3 unofficial delayed, no SLA.** Off by default (`yfinance.enabled: false`); `cli report --yfinance` enables one run. Adjusted OHLC via adjclose ratio, SQLite cache, throttle/backoff, 403/429 hard stop, failures raise + warn (no silent fallback), discrepancy vs stored EOD flagged. See `docs/phaseA-yfinance.md`. |
| **News / fundamentals** | Results, shareholding, catalysts | Research step with dated, linked sources (exchange filings first, then reputable financial press). No scraping behind paywalls/logins. Fundamentals/news scores are inputs to `ranking.py`, supplied by that step — the code never invents them. |

Known data gaps: delivery % reliability, pledge % reconciliation for some
names, Q3 results dates, GIFT NIFTY on weekends, short listing history for
recently listed names (EMA200 thin), NSE holiday calendar must be checked each run
(holiday → market-closed note + next-session context).

## How ranking avoids fooling itself

- **Category breadth > raw count**: five near-identical RSI scanners
  agreeing is weaker than three independent methods agreeing. Per-scanner
  consensus `weight` is honoured too (SC20 counts 0.25, not 1).
- **Uniform eligibility gates are hard gates; NIFTY 200 is overlay
  only**: almost all audited scanners scan broad cash (ETFs/penny/
  illiquid included), so `filters.py` flags sub-₹50, sub-100k-volume,
  thin-history and suspended names identically for every symbol
  (index membership never gates or boosts), and ranking places every
  tradable row above every
  non-tradable row (flagged rows stay visible, never silently dropped).
  Missing verification data is a printed warning, not a silent pass.
- **Coverage is printed**: missing components score neutral 50 and the row
  shows what % of weight was actually observed.
- **R:R gate** (decided 21 Dec 2026): passes iff Target 1 ≥ 1.5R AND
  Target 2 ≥ 2.0R (`risk.target1_min_r`/`target2_min_r`) — book partial
  profit at T1, trail the rest toward T2. Otherwise WAIT, unless a
  validated strategy justification is passed explicitly and recorded.
  Section G shows T1 R and T2 R separately.
- **Extension gate**: stocks that already ran (e.g. BSE +9.21% on
  18 Dec 2026) get WAIT/pullback zones, not chase entries.
- **Backtests**: next-bar entry, stop-before-target same-bar, full costs +
  slippage, point-in-time universe hook, in/out-of-sample and regime
  splits. Current-membership universes are flagged survivorship-biased.
- **Prediction log**: every emitted signal is logged before its outcome;
  win rate, profit factor, expectancy, drawdown by strategy/scanner/regime;
  formal reviews at 30/60/90 trading days.

## Storage

Default: CSV (`data/`, `logs/predictions.csv`) + SQLite via
`storage.py` (scanner_results, daily_ranking, signals, outcomes) — zero
credentials. Upgrade paths, same table shapes: Google Sheets (gspread +
service account you own) or PostgreSQL (psycopg). Neither is required.

## Deployment

**Primary orchestrator: Muse scheduled report** — a weekday 08:30 IST
Asia/Kolkata job (provisioned separately; the repository does not install
scheduler services) that checks NSE holidays, ingests scanner exports, runs
this pipeline, performs sourced market/fundamental/news research, fills report
Sections A–H, logs predictions, and delivers in chat. A 09:32 IST recheck
validates gap/triggers after the open (VWAP/opening-range do not exist
pre-market and are never fabricated).

The reviewable scheduler contract is `config/schedules.yaml`. It
records the 08:30 pre-market report, 5-minute intraday monitor with 15-minute
digest, and 19:30 BSE EOD refresh in Asia/Kolkata. It is declarative only:
external scheduler provisioning remains separate, and the intraday runner
requires dynamically discovered symbols plus completed, source-labelled bars.

Alternatives:
- **Local cron/systemd**: `30 8 * * 1-5 cd ~/workspace/stock-intelligence && PYTHONPATH=src python3 -m stock_intel.cli report --date $(date +\%F) --results data/results-$(date +\%F).csv` — still needs exports + research inputs prepared.
- **n8n-equivalent**: see `docs/n8n-workflow.md` for the node-by-node
  workflow (schedule → fetch/export reminder → aggregate → indicators →
  AI research → report → notify). Any scheduler works; the Python package
  is the engine.


### Packaging and scheduler boundaries

- **Editable-only installation is supported in this phase.** Use
  `python -m pip install --no-deps --no-build-isolation -e .` from the
  repository root. The CLI resolves configuration, sample data, and runtime
  stores using repository-relative paths; a normal wheel/non-editable
  `pip install .` relocates the package and is not currently supported.
  Do not treat the console entry point as a self-contained installed
  application until data/config path resolution is moved behind an explicit
  repository-root or user-config setting.
- **Schedules are reviewable documentation, not an active scheduler.**
  `config/schedules.yaml` is not loaded or enforced by application code.
  An external orchestrator must implement the timezone, holiday/session
  gates, command arguments, and input preparation. The pre-market job does
  not itself ingest Chartink exports; those inputs must be supplied first.
  The intraday job remains disabled until D0 validates bar timestamps,
  cache freshness and forming-bar exclusion and provides
  `completed_5m_bars_csv`. The BSE EOD command's default target date uses
  the host's local date; an external scheduler should pass an explicit
  Asia/Kolkata trading date.
- **Ruff and mypy are configured but currently non-gating.** Claude's review
  found 109 Ruff findings and a mypy internal error with the pinned versions.
  CI intentionally gates tests, legacy direct-script compatibility and the
  hardcoded-symbol audit only; green CI is not a lint/type-check pass.
  Follow-up: resolve the existing Ruff findings and mypy compatibility
  failure, then add both commands as required CI steps in a separate
  engineering-tooling change.

## Error handling & monitoring

- Ingestion failures (missing columns, blocked page, 403/429) raise with a
  plain-language cause; the report states the gap instead of guessing.
- Rate limits: stop that provider for the run, preserve partial progress,
  report — never evade with retries/IP rotation.
- `logs/predictions.csv` + `performance` command = audit trail; review
  scanner/strategy evidence at 30/60/90 trading days and demote losers in
  `config/scanners.yaml` (`signal_eligible: false`) rather than deleting
  history.
- Tests: `python -m pytest -q` is the primary suite. Existing files
  remain directly runnable with `PYTHONPATH=src python3 tests/test_*.py`;
  CI exercises both paths. `scripts/audit_hardcoded_symbols.py` runs
  the production/config governance checks.

## Project structure

```
config/            profile.yaml, scanners.yaml (audited 20 active + SC02/SC04 disabled),
                  monitoring.yaml (dynamic limits/rules, no symbols), intraday.yaml
src/stock_intel/   config, ingest, aggregate, filters, indicators, ranking,
                   signals, risk, report, tracking, backtest, storage, cli,
                   monitoring (dynamic universe), universes
data/sample/       Fri 18 Dec 2026 scanner results (277 rows, 202 symbols)
data/universe/     nifty200.txt
reports/           generated pre-market reports (draft labelled)
logs/              predictions.csv (created on first report with signals)
tests/             smoke tests
docs/              scanner-audit-2026-12-20.md, n8n workflow description
```

## Limitations

- No live prices pre-market; Monday gaps can invalidate Friday levels.
- Chartink free data is delayed; intraday scanners need post-open rechecks.
- Fundamentals/news scoring depends on the research step's sourcing quality.
- Backtest evidence so far: SC01 (intraday, EOD exit) and SC08 (swing) are
  paper-trade candidates only; nothing is proven profitable after costs,
  and swing scanners underperformed Nifty 200 buy-and-hold 2023–2026.
  Audited additions SC11–SC22 have no independently verifiable backtest
  evidence yet (pass-count history only) — they contribute consensus
  breadth, not proven edge, until backtested in-house.
- Position sizing assumes liquidity at the stop; gap-through-stop risk is
  real and is why risk per trade is capped at 0.5–1%.

## V2 Phase 1 — instrument master (20 Dec 2026, not yet live-integrated)

`src/stock_intel/instruments.py`: ISIN-canonical instrument master.
NSE `EQUITY_L.csv` and BSE security-master/bhavcopy-style CSVs parse into
listings; same-ISIN NSE+BSE rows merge into one instrument with both
exchange symbols/codes; missing ISINs are flagged, never invented;
same-symbol/different-ISIN collisions are flagged and excluded from
tradable. Eligibility flags separate the **broad discovery universe**
(all listed, incl. SME/trade-to-trade/ETF/suspended) from the **narrow
tradable universe** (configurable gates; defaults exclude SME, T2T
(BE/BZ, BSE T/XT/Z), ETFs, suspended, and <252 calendar days since
listing). SQLite effective-date history (`instrument_listings`
valid_from/valid_to) detects symbol changes and delistings without
deleting rows. **Universe gate corrected 21 Dec 2026:** discovery is broad across
eligible NSE/BSE equities; NIFTY 200 membership is an overlay
attribute/metrics only — never a tradability gate or ranking bonus.
Uniform liquidity/price/history/suspension/data-quality gates apply to
every symbol; F&O eligibility is separate metadata. Missing/unverified/
stale overlay data degrades the overlay to UNAVAILABLE (membership
unused), never fail-open. See
`docs/reports/universe-gate-correction-report.md`.

```bash
PYTHONPATH=src python3 -m stock_intel.cli instruments \
  --nse data/instruments/raw/EQUITY_L_2026-12-20.csv \
  [--bse path/to/bse_security_list.csv] --as-of 2026-12-20 \
  --out data/instruments/instrument_master_2026-12-20.csv \
  --db data/instruments/instrument_master.db
PYTHONPATH=src python3 tests/test_instruments.py   # 10 tests, no pytest needed
```

Seed snapshot 20 Dec 2026 (official NSE file, one polite fetch):
2,658 instruments, all with ISIN; discovery 2,658; tradable 2,090
(211 trade-to-trade and 397 under the 252-day history gate excluded,
40 both). EQUITY_L is main-board only (EQ 2,447 / BE 178 / BZ 33) —
NSE SME and ETFs are published separately, hence 0 in this seed.
BSE: no verified clean official public master file, so download the
security list/bhavcopy CSV manually from bseindia.com and pass `--bse`;
header aliases (SC_CODE/SC_NAME/SC_GROUP/ISIN_CODE etc.) are handled.
Status register: `docs/implementation-status-register.md`;
baseline: `baseline/2026-12-20/`.

## V2 Phase 2 — data foundation (21 Dec 2026, broker-independent, not live-integrated)

`market_data.py` (provider-neutral interfaces + provenance/status:
VERIFIED/SECONDARY/UNVERIFIED/STALE/UNAVAILABLE/DISCREPANCY),
`eod.py` (NSE/BSE UDiFF + legacy bhavcopy parsers, normalisation to the
ISIN master, quarantine, missing-bar calendar, cross-exchange
reconciliation), `market_store.py` (SQLite: source_observations,
ohlcv_bars, corporate_actions, data_ingestion_runs,
data_quality_events, exchange_files, provider_capabilities; idempotent,
raw files retained never overwritten). **Broker selection deferred:**
interface + disconnected/mock providers only — no connection,
credentials or order endpoints (`docs/adr-broker-selection-deferred.md`,
`docs/broker-capability-matrix.md`, `docs/broker-adapter-design.md`).

Real seed: official BSE UDiFF bhavcopy Fri 18 Dec 2026 — 5,126 bars,
0 quarantined, 2,473 ISINs match the Phase 1 NSE master; raw file in
`data/raw/bse/2026-12-18/`, DB `data/market/market_data.db`
(gitignored, regenerable). NSE official bhavcopy fetch returned
HTTP 403 (single polite request, provider stopped, BLOCKED run
logged): NSE EOD is **MANUAL_REQUIRED** — download the bhavcopy
CSV/ZIP manually and ingest it. Coverage honesty:
`docs/data-coverage-phase2.md`. Live reports/ranking/risk/schedules
unchanged.

```bash
PYTHONPATH=src python3 -m stock_intel.cli eod-ingest --exchange BSE \
  --file data/raw/bse/2026-12-18/BhavCopy_BSE_CM_0_0_0_20261218_F_0000.CSV \
  --master data/instruments/instrument_master_2026-12-20.csv
PYTHONPATH=src python3 -m stock_intel.cli eod-coverage
PYTHONPATH=src python3 tests/test_phase2_data.py   # 11 tests, no pytest
```

## V2 Phase 3 — analytics engines, shadow mode (21 Dec 2026)

`src/stock_intel/analytics/` (SHADOW_ONLY; feeds no live report,
signal or schedule): market regime engine (BULLISH / BEARISH /
SIDEWAYS / HIGH_VOLATILITY_STRESS with derived confidence and
coverage disclosure), sector rotation engine (configurable weights;
real output **UNAVAILABLE** until sector index history is ingested —
rankings are never fabricated), relative-strength engine
(RS = stock − benchmark, pp) and a unified daily snapshot rendered to
`reports/phase3/daily-market-intelligence.md`.

Data reality: BSE official UDiFF bhavcopy history backfilled into the
Phase 2 SQLite store (see `docs/reports/phase3-historical-data-backfill.md`
for exact coverage/hashes); NSE bhavcopy and index files returned
HTTP 403 and remain MANUAL_REQUIRED/UNAVAILABLE. The RS/regime
benchmark is therefore an explicitly labelled BSE A/B-group
equal-weight proxy (unadjusted, winsorised) — never called NIFTY.
Prices are UNADJUSTED (corporate actions not yet ingested).

```bash
PYTHONPATH=src python3 -m stock_intel.cli analytics-shadow --as-of 2026-12-18
PYTHONPATH=src python3 tests/test_phase3_analytics.py   # 8 tests, no pytest
```

Complete project report: `docs/reports/META-MUSE-V2-COMPLETE-PROJECT-REPORT.md`;
Phase 3 delivery: `docs/reports/META-MUSE-PHASE3-DELIVERY-REPORT.md`.

## V2 Phase 3.1 — validation & calibration (21 Dec 2026, shadow/research)
Data reconciliation, corporate-action/benchmark/sector validation,
RS calibration and leader validation (v2.0 candidates shadow-parallel,
v1.0 defaults preserved), and India-native modules adapted from
Day Trader skill concepts (MIT upstream, independently implemented;
broker/Pelosi excluded): `strategies/scanner`, `strategies/entry`,
`risk_v2/`, `backtesting_v2/scenario_simulator`, `news/`, `alerts/`,
`fundamentals/`, `corporate_actions.py`. Report:
`docs/reports/phase3.1-validation-report.md`.

## Phase 2 — end-to-end repo run (22 Dec 2026)
Swing entry/stop/T1/T2 are calculated in code from daily price bars
(`signals.swing_levels`, thresholds in `config/profile.yaml: swing:`),
approved rules: long-only; close>EMA20&EMA50, RSI 50–70, relvol
≥1.2×20d; trigger prior-day high+0.1%, zone +0.5%, no chase >2% gap;
stop max(10-session swing low, entry−1.5×ATR14), ≥0.5×ATR below entry,
reject stop distance >8%; T1 entry+1.5R (partial 50%), T2 entry+2.5R or
prior swing high if nearer but ≥2.0R else WAIT; invalidation
close<EMA20 or stop; time stop 15 sessions; ≥60 bars + verified
liquidity, missing/stale = warning + WAIT. `cli report` without
`--levels` runs scanner CSV → consensus → filters → snapshots →
ranking → swing levels → signals → portfolio caps → report.
Chartink fetch uses the public page's own mechanism (embedded
`atlas_query` + POST `/screener/process`); 403/429/connection-drop
stops the provider for the run — CSV export remains the fallback.
Stale bars/scanner data older than `data_quality.stale_max_age_days`
print a STALE DATA WARNING at the top of the report.
Scheduling/delivery: repo-based Muse cron jobs outside git
(`repo-premarket-report` Mon–Fri 08:30 IST, `repo-intraday-monitor`
5-min ticks/15-min digest, WhatsApp delivery); no secrets in repo —
none are needed (public data, manual execution, no broker).

## Phase 3 — proof + BSE EOD refresh (22 Dec 2026)
Same-code swing backtest (`backtest.run_swing_backtest`, CLI
`backtest-swing`): live `swing_levels`/`make_signal`/caps/sizing,
partial 50% at T1, stop to entry, trail to T2, itemised Indian
delivery charges + slippage (config `charges:`), train/untouched-test
split, equal-weight universe proxy benchmark. Result: negative in
both periods (97 trades, PF 0.64) — rules not proven; see
`docs/reports/phase3-proof-report.md`. Paper-trade log
(`logs/paper_trades.csv`) is automatic from `cli report`, idempotent,
partial exits + net P&L + scanner IDs/regime; `cli paper-performance`.
Daily BSE EOD refresh: `scripts/refresh_bse_eod.py` /
`cli eod-refresh-bse` (idempotent, failure = WARNING + untouched
data); proposed schedule Mon–Fri 19:30 IST, no secrets needed.

## Phase A — yfinance tier-3 provider (22 Dec 2026)
`YFinanceProvider` (unofficial delayed, opt-in, off by default) +
sourced NSE holiday calendar (`config/nse_holidays.json`, official
2026 CM list) + NIFTY 50 (`^NSEI`) benchmark feeding regime/RS and
ranking's RS component via date-aligned `rs_vs_bench_pp`. Details:
`docs/phaseA-yfinance.md`; report: `docs/reports/phaseA-report.md`;
offline tests: `PYTHONPATH=src python3 tests/test_phaseA_yfinance.py`.

## Phase C — adjusted-history swing evidence vs actual NIFTY 50

The separate `backtest-adjusted` CLI accepts source-labelled, explicitly
ADJUSTED stock OHLCV CSV plus actual NIFTY 50 `^NSEI` adjusted OHLCV CSV (with an explicit `symbol=^NSEI` column).
It reports strategy and benchmark train/test/overall returns, with delivery
charges and slippage itemised. Training is physically truncated at the
chronological split; held-out test signals start only at `test_start`.

See `docs/phaseC-adjusted-backtest.md` for the required CSV schemas,
provenance rules, and command. The reported 22 Dec 2026 run and its caveats
are in `docs/reports/phaseC-adjusted-backtest-report.md`. The input source must be
retained (Yahoo Finance is tier-3 unofficial delayed with unknown delay).
This is research evidence only; it does not place orders. The legacy
`backtest-swing` command remains separate and uses unadjusted BSE history
plus an equal-weight universe proxy, not ^NSEI.
