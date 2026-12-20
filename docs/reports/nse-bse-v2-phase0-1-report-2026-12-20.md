# NSE/BSE Market Intelligence V2 — Phase 0 + Phase 1 delivery report
## 20 Dec 2026 (IST) · Approved by the user 23:49 IST

**Scope honoured:** V1 functionality and all schedules preserved. No cron
jobs, ranking weights, risk gates (incl. the open 1.5R/2R conflict),
report sections, or live-report universe behaviour were changed — verified
by `git diff` against the Phase 0 baseline: `config/`, `ranking.py`,
`risk.py`, `signals.py`, `report.py`, `filters.py` are byte-identical.
No orders, no credentials, no signups, no login automation.

---

## Phase 0 — baselines (done)

- **Git initialised** in both repos, local identity `Muse <muse@localhost>`:
  - V1 `stock-intelligence/` — baseline commit
    **`6319e43729b87e0b2113abb96e402e5e5daab7d6`**
  - Starter `stock-intelligence-v2/meta-muse-nse-bse-v2/` —
    baseline commit **`ecffbc1`** (short hash; scaffold only, still not
    wired into anything)
  - `.gitignore` in both: `__pycache__`, `.env`/secrets, logs, generated
    reports, `data/results-*.csv`, `*.db`. Sample data and configs committed.
- **Baseline snapshot** at `stock-intelligence/baseline/2026-12-20/`:
  copies of all three configs, scanner audit, n8n doc, latest report draft,
  README, requirements, NIFTY 200 list + SHA-256 hashes of the live files
  and the schedule/conflict record in `BASELINE.md`.
- **Baseline test record:** V1 smoke **8/8 PASS**; starter **7/7 PASS** run
  directly (pytest not installed in this environment).
- **Implementation-status register** created:
  `stock-intelligence/docs/implementation-status-register.md`
  (SPECIFIED/SCAFFOLDED/IMPLEMENTED/TESTED/INTEGRATED/PRODUCTION VERIFIED
  per module; nothing is marked integrated/production-verified that isn't).

## Phase 1 — canonical instrument master (done, tested, NOT live-integrated)

New module `src/stock_intel/instruments.py` (+ `instruments` CLI
subcommand, README section):

- **Parsers:** NSE `EQUITY_L.csv` exact format; BSE security-master /
  bhavcopy-style CSV with header aliases (SC_CODE/SC_NAME/SC_GROUP/
  ISIN_CODE, Scrip Code/Name, etc.).
- **ISIN-canonical identity:** same-ISIN NSE+BSE rows merge into one
  instrument with both exchange symbols/codes. Missing/invalid ISIN rows
  are kept, flagged `missing_isin`, never merged, never tradable, no
  invented identity. Same symbol with different ISINs → separate rows,
  flagged `symbol_collision`, excluded from tradable.
- **Eligibility:** SME (NSE SM/ST, BSE M/MT/MS), trade-to-trade/surveillance
  (NSE BE/BZ, BSE T/XT/Z/ZP), ETF (word-boundary name match — real-data
  regression: Brainbees/FIRSTCRY is not an ETF), suspended/inactive status,
  listing date + calendar history days. Configurable gates
  (`EligibilityConfig`); defaults exclude SME/ETF/T2T/suspended and
  <252 days history from tradable. **Discovery universe** (broad) and
  **tradable universe** (narrow) are separate flags on every row.
- **Effective-date history:** SQLite `instruments` + `instrument_listings`
  (`valid_from`/`valid_to`) + `instrument_snapshots` (content hash),
  consistent with existing `storage.py` shapes. Symbol changes close/open
  listing rows; listings absent from a later snapshot are closed
  (delisting detection), only for exchanges covered by that snapshot —
  an NSE-only file never closes BSE rows. Idempotent re-apply. Pure
  `diff_snapshot` helper included. CSV export of the master.

### Real-data seed (official NSE file)

One polite fetch of
`https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv`
→ **HTTP 200, 187,755 bytes**, saved as
`data/instruments/raw/EQUITY_L_2026-12-20.csv`
(sha256 `f8eff4d7…360a2`). No 403/429; no retry needed.

| Measure | Count |
|---|---|
| Instruments (all with valid ISIN, 0 missing, 0 collisions) | **2,658** |
| Series mix | EQ 2,447 · BE 178 · BZ 33 |
| Discovery universe | **2,658** |
| Tradable universe (default gates) | **2,090** |
| Excluded | 568 (211 trade-to-trade; 397 under 252-day history; 40 both) |
| SME / ETF / suspended in seed | 0 / 0 / 0 — EQUITY_L is main-board only; NSE SME & ETFs are separate files |
| BSE-listed / dual-listed | 0 / 0 — see BSE note below |
| NIFTY 200 coverage check | 200/200 symbols present in master |
| Permanent watchlist | All 5 present, EQ series, tradable-flagged (GROWW listed 12-Nov-2025, MEESHO 10-Dec-2025 — both clear the 252-day gate) |

Master CSV: `data/instruments/instrument_master_2026-12-20.csv`
(sha256 `d261e390…805b1`); SQLite history seeded at
`data/instruments/instrument_master.db` (gitignored, regenerable).

**BSE note (honest gap):** no clean official public BSE master file was
verified, and undocumented endpoints were not scraped. BSE ingestion is
implemented and tested against bhavcopy-style fixtures; to seed real BSE
rows, download the security list / equity bhavcopy CSV manually from
bseindia.com and run the CLI with `--bse <file>` (steps in
`data/instruments/README.md`). Dual-listed merging activates then.

### Tests

- `tests/test_instruments.py` — **10/10 PASS** (runnable without pytest):
  NSE parse, BSE parse + aliases, ISIN dual-listing merge, missing-ISIN,
  eligibility gates + configurability, BSE group/suspended gates, ETF
  false-positive regression, symbol collision, diff (symbol change +
  delisting), SQLite effective-date history (idempotency, close/open,
  cross-exchange safety).
- V1 regression `tests/test_smoke.py` — **8/8 PASS**, unchanged.

### Commits

| Repo | Commit | What |
|---|---|---|
| stock-intelligence | `6319e43` | Phase 0 baseline |
| stock-intelligence | **`23d007ac9d0281e689915454035780852c9d0d51`** | Phase 1 instrument master + seed + tests + README |
| starter | `ecffbc1` | Phase 0 baseline (scaffold as supplied) |

Files changed in Phase 1: `src/stock_intel/instruments.py` (new),
`tests/test_instruments.py` (new), `src/stock_intel/cli.py` (+subcommand),
`README.md` (+section), `data/instruments/` (raw seed, master CSV, README).
Working trees clean in both repos.

## Status honesty

- **Implemented + tested:** instrument master (parsers, merge, eligibility,
  history, export, CLI), seeded with real NSE data.
- **Not integrated:** the master does not feed live reports, ranking, or
  universe selection. Live reports remain NIFTY 200 until shadow mode +
  approval. Status register reflects this.
- **Still scaffolded/specified:** everything from Phase 2 onward (broker
  adapter, regime/sector/RS engines, strategy lab, unified scores,
  portfolio risk, ML, EOD/weekly reports).

## What remains — your decisions

1. **Broker API choice** (Phase 2 gate): Upstox V3 recommended (₹0 API),
   Kite Connect ₹500/mo, FYERS free/Prime. Needs your account; token via
   secure vault; data-only, no order endpoints.
2. **The 5 open conflicts** (unchanged): 1.5R Target-1 vs 2R gate ·
   broad discovery universe in live reports · V2 Sections A–H redefinition ·
   risk defaults 0.5%/4 positions vs V1 0.75%/5 · intraday cap 25 vs 15.
3. Optional: manual BSE security-list download to complete dual-listing
   merge with real data; NSE SME/ETF files if SME/ETF discovery is wanted.

**Next phase on your word:** Phase 2 (broker adapter + exchange EOD
reconciliation) once the broker is chosen; Phase 3 (regime/sector/RS
engines as tested code) can proceed in parallel without any account.
