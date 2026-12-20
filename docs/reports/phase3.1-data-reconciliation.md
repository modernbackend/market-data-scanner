# Phase 3.1 — Data reconciliation (Task A)
## 21 Dec 2026 · SHADOW_ONLY data layer · read-only audit, no source data modified

Baseline commits verified present: `6319e43` (Phase 0), `23d007a`
(Phase 1), `548dd88` (Phase 2), `c133cc3` (Phase 3). Databases audited
read-only (`mode=ro`): `data/market/market_data.db` (bars, runs,
analytics) and `data/instruments/instrument_master.db` +
`data/instruments/instrument_master_2026-12-21.csv` (master snapshot).
Every number below was produced by the SQL shown (or the named code
path) against those files on 21 Dec 2026. Nothing was adjusted to
force agreement; the two genuine discrepancies found are reported in
§7.

## 1. Headline: the four counts measure four different things

| Count | What it actually is | Produced by |
|---|---|---|
| **1,279,952 bars / 8,855 identities** | Every stored BSE bar, all series/groups, 259 sessions 2025-12-01→2026-12-18; identities = distinct ISINs | Phase 2/3 ingestion (`ohlcv_bars`) |
| **556,836 bars** | The subset the shadow analytics actually load: BSE **series A/B only, ISIN starting `INE`, close > 0** | `cli.py:219` `load_bars(..., eligible_only=True)` → `snapshot.py:95-96`; report coverage prints `len(bars)` (`snapshot.py:190-191`), so "bars" and "eligible_bars" are identical by construction |
| **2,368 breadth universe** | Eligible ISINs **present on the last session** (2026-12-18) | `snapshot.py:137-138` `breadth_inputs`: non-null closes in the last pivot row |
| **2,454 RS evaluated** | Eligible ISINs with **≥63 eligible sessions** anywhere in the window, whether or not they traded on 2026-12-18 | `relative_strength.py:26` `min_sessions=63`, applied at `:156` |

There is no missing-data gap between them: 556,836 is a deliberate
universe filter (43.5% of stored bars), and 2,368 vs 2,454 differ
because breadth requires presence on the final day while RS requires
history depth. Their overlap is 2,254 ISINs (§5).

## 2. Raw → stored → valid (ingestion reconciliation)

```sql
SELECT status, COUNT(*) runs, SUM(rows_seen) seen,
       SUM(rows_stored) stored, SUM(rows_quarantined) quar
FROM data_ingestion_runs GROUP BY status;
-- BLOCKED 1 (NSE 403) | FAILED 1 | OK 254 (seen 1,255,713)
-- PARTIAL 4 (seen 19,449, stored 19,445, quarantined 4)
-- totals: seen 1,275,162, stored 1,275,158, quarantined 4
```

Run totals alone do **not** sum to stored bars — see §7.1. Full
reconciliation: 1,275,162 seen in run records + 4,794 bars for
2026-06-04 (whose only run row is the FAILED orphan with zero counts)
= **1,279,956 raw rows seen = 1,279,952 stored + 4 quarantined**.
Quarantined (invalid OHLC in the official file, retained as quality
events, never repaired): IDEA# 2025-12-03, NCC# 2026-01-27,
IRFC# 2026-02-23 (`invalid_high`), MIT 2026-07-29 (`invalid_low`).
The 5th quality event is the NSE HTTP 403 `ingestion_failed`.

```sql
SELECT COUNT(*) bars, COUNT(DISTINCT identity_key) identities,
  COUNT(DISTINCT isin) isins, COUNT(DISTINCT trading_date) sessions,
  MIN(trading_date), MAX(trading_date),
  SUM(isin IS NULL OR isin='') missing_isin_bars,
  SUM(close<=0 OR close IS NULL) nonpos_close,
  SUM(delivery_qty IS NOT NULL) delivery_bars,
  SUM(adjusted_close IS NOT NULL) adj_bars FROM ohlcv_bars;
-- 1279952 | 8855 | 8855 | 259 | 2025-12-01 | 2026-12-18 | 0 | 0 | 0 | 0
```

Definitions: `identity_key = 'ISIN:<isin>'` when an ISIN exists
(`market_data.py:66-70`); every stored bar has one, so identities =
ISINs = 8,855 and **missing-ISIN bars = 0** (the missing-ISIN path is
fixture-tested only). All bars: exchange BSE, interval `1d`, source
`bse_bhavcopy_file`, status VERIFIED, adjustment_status UNADJUSTED.
`source_observations` = 1,279,952 rows / 8,855 entities — exactly 1:1
with bars. `exchange_files` = 259 files, 218,778,512 bytes total.
Bars per session: min 4,696 (2026-01-01), median 4,927, max 5,321
(2026-11-16), last day 5,126.

Duplicates — none, by three independent checks:

```sql
SELECT COUNT(*) FROM (SELECT 1 FROM ohlcv_bars
  GROUP BY exchange,identity_key,trading_date,interval,source
  HAVING COUNT(*)>1);                       -- 0 (also the PK)
SELECT COUNT(*) FROM (SELECT 1 FROM ohlcv_bars
  GROUP BY exchange,isin,trading_date HAVING COUNT(*)>1);  -- 0
-- pandas pivot (date x ISIN, aggfunc=last) on eligible bars:
-- 556,836 non-null cells = 556,836 rows, 0 cells collapsed
```

## 3. Where the other 723,116 bars go (series + ISIN-prefix filter)

```sql
SELECT series, COUNT(*) bars, COUNT(DISTINCT isin) isins
FROM ohlcv_bars GROUP BY series ORDER BY bars DESC;
```

| Series | Bars | ISINs ever in series | | Series | Bars | ISINs |
|---|---|---|---|---|---|---|
| B | 420,761 | 2,257 | | G | 13,954 | 657 |
| X | 304,616 | 1,814 | | E | 9,610 | 46 |
| A | 185,920 | 837 | | IF | 4,311 | 26 |
| F | 103,389 | 2,669 | | P | 3,270 | 52 |
| XT | 84,013 | 1,154 | | R | 807 | 112 |
| M | 68,137 | 543 | | MS | 777 | 7 |
| T | 43,140 | 690 | | ZP | 333 | 6 |
| MT | 19,870 | 434 | | TS | 181 | 8 |
| Z | 16,848 | 128 | | W | 15 | 1 |

Series ISIN counts sum to 11,441, not 8,855: 2,401 ISINs appear in
more than one series during the window (6,454 in exactly 1; 2,241 in
2; 136 in 3; 23 in 4; 1 in 5) — group migration (e.g. X→B, B→T) is
normal BSE behaviour, and eligibility is evaluated **per bar**, so a
stock enters/leaves the analytics universe when its group changes.
Non-A/B series (X/XT illiquid equity, T/XT trade-to-trade, Z
surveillance, M/MT/MS SME, F/G debt, E/IF fund/InvIT units, R rights,
etc.) are stored and discoverable but excluded from regime/breadth/RS
by the `series IN ('A','B')` rule. That exclusion is a methodology
choice, not data loss — but it must be disclosed wherever "universe"
is quoted: the analytics universe is main-board A/B equity only.

```sql
SELECT COUNT(*) total, SUM(series IN ('A','B')) ab,
  SUM(series IN ('A','B') AND isin LIKE 'INE%') ab_ine,
  SUM(series IN ('A','B') AND isin LIKE 'INE%' AND close>0) eligible
FROM ohlcv_bars WHERE exchange='BSE' AND trading_date<='2026-12-18';
-- 1279952 | 606681 | 556836 | 556836
```

Cascade: 1,279,952 → **606,681** A/B (−673,271 other series) →
**556,836** INE-prefixed (−49,845 A/B bars whose ISIN is not `INE`:
mostly `INF` mutual-fund/ETF units, 65,777 bars/342 ISINs overall,
plus `IN0/IN9/IN1…` debt and other instruments) → close>0 removes 0.
The `INE%` rule is an equity heuristic, not an instrument-type check;
it works here because fund/debt ISINs use other prefixes, but it
should be replaced by the master `instrument_type` join before any
live use.

## 4. Instrument master: discovery vs tradable

Master = 5,311 ISINs (EQUITY 4,546, ETF 696, DEBT 48, REIT_INVIT 18,
RIGHTS 3); listings 2,658 NSE + 5,126 BSE; 2,473 dual-listed, 185
NSE-only, 2,653 BSE-only. Discovery universe = all 5,311;
**tradable = 2,090; discovery-only = 3,221**. Top exclusion reasons
(`instruments.py:265-310` gates: SME/ETF/T2T/debt/REIT/rights flags,
listing-date history <252 calendar days, unknown listing date):
`unknown_listing_date` 1,190; `etf;unknown_listing_date` 696;
`sme;unknown_listing_date` 406; `trade_to_trade;unknown_listing_date`
292; `trade_to_trade` 171; short-history variants ~260. Missing ISIN
0, symbol collisions 0, suspended 0 in this snapshot.

Cross-checks against bars (pandas set arithmetic on distinct ISINs):
eligible ISINs 2,645, of which 2,575 are in the master and **70 are
not** (e.g. BNAGROCHEM, INTERARCH, HINDWAREAP, BANSALWIRE, and KMEW
under two ISINs — names that left the 2026-12-18 BSE snapshot through
delisting/merger/ISIN change but have history in the window; correct
point-in-time behaviour, and exactly why the master snapshot must not
be used as a historical universe). 3,673 bar-ISINs are absent from the
master (mostly non-A/B instruments never in the snapshot merge).
129 master ISINs have no bars — all 129 are NSE-only listings (no NSE
bhavcopy ingested). Tradable ∩ eligible-bars = 1,992; 653 eligible
ISINs are not tradable-flagged (mostly BSE-only unknown listing date);
98 tradable ISINs have no eligible bars. **The analytics universe and
the tradable universe are different sets** — RS leaders can be
discovery-only names; nothing in Phase 3 joins the two.

## 5. Breadth 2,368 vs RS 2,454 — exact set reconciliation

```sql
SELECT COUNT(*) isins_total, SUM(sessions>=63) ge63,
  SUM(last_date='2026-12-18') traded_last,
  SUM(sessions>=63 AND last_date='2026-12-18') ge63_and_last,
  SUM(sessions>=63 AND last_date<>'2026-12-18') ge63_stale,
  SUM(sessions<63 AND last_date='2026-12-18') lt63_and_last
FROM (SELECT isin, COUNT(*) sessions, MAX(trading_date) last_date
      FROM ohlcv_bars WHERE exchange='BSE' AND series IN ('A','B')
        AND isin LIKE 'INE%' AND close>0 GROUP BY isin);
-- 2645 | 2454 | 2368 | 2254 | 200 | 114   (neither: 77)
```

Eligible ISINs by history depth: ≥252 sessions 1,536; 126–251: 665;
63–125: 253; 21–62: 140; <21: 51. So:

- **RS evaluated 2,454** = ≥63 sessions. It includes **200 stale
  names** whose last eligible bar predates 2026-12-18 (26 last traded
  2026-12-17, then a long tail; oldest SILVERTUC/MEERA, last
  2026-03-05 with 65 sessions). For stale names `last_close` is the
  last traded close (`relative_strength.py:148-149`) while horizon
  returns require trading at both pivot ends (`:168-170`), so most
  return/RS fields are null and the score renormalises over what
  remains — they are "evaluated" but effectively unscored. This
  should be disclosed or gated (e.g. last bar within 5 sessions)
  before RS output is quoted.
- **Breadth universe 2,368** = present on 2026-12-18, including 114
  names with <63 sessions (recent listings/group entrants).
- Denominators inside breadth (replicated exactly): % above EMA20
  782/2,368 = 33.02%; above EMA50 771/2,368 = 32.56% (EMA computed
  over the full pivot incl. NaN gaps, `snapshot.py:141-147`);
  adv/dec uses only names present both days: 1,041 adv / 1,264 dec /
  30 unchanged of 2,335 both-days names (33 of the 2,368 were absent
  2026-12-17); new highs 85 / lows 150 vs prior-258-session extremes,
  denominator implicitly the 2,368 present (2,643 ISINs have any
  prior bar; 2 first appear on the last day).
- RS liquidity gate (price ≥₹20 and median 20-session turnover
  ≥₹50 lakh, `relative_strength.py:27-28`): **830 eligible**,
  replicated exactly. Of 2,454 evaluated, 296 fail price and 1,613
  fail turnover (overlap exists). Only the 830 are persisted to
  `relative_strength_snapshots` (830 rows × 2 runs at same as_of);
  the other 1,624 evaluated names leave no persisted trace.

## 6. Code-path summary (which filter makes which count)

`cli.py:219` loads eligible-only bars → `snapshot.build_snapshot`:
coverage `bars = eligible_bars = len(loaded)` (556,836 — the label
"bars" in the daily report therefore does **not** mean stored bars);
`proxy_benchmark` and `breadth_inputs` re-apply `eligible_bars()`
(no-op on already-filtered input) and pivot date×ISIN; breadth
universe = last-row non-null count (2,368);
`compute_relative_strength` receives eligible bars and counts
≥63-session ISINs (2,454), liquidity subset 830. Regime consumes
breadth + proxy only. Sector receives no closes → UNAVAILABLE.

## 7. Discrepancies found (not forced to agree)

1. **Ingestion-run provenance gap, 2026-06-04.** Its 4,794 bars and
   exchange file exist, but the only run row is the FAILED orphan
   (`rows_seen=rows_stored=0`, "file re-ingested idempotently"). The
   re-ingestion created no OK run record, so run-table sums
   understate stored bars by exactly 4,794. Data is complete;
   provenance accounting is not. Fix (coordinator): backfill a
   corrective run record or amend the FAILED row's detail with the
   re-ingestion counts — do not edit bar data.
2. **Stale proxy/regime numbers in Phase 3 summary docs.** The daily
   report and a fresh replication from the DB agree: proxy returns
   1w −0.89%, 1m −0.93%, 3m −2.74%, 6m −1.35%, 12m **+4.02%**; trend
   score 44.1. The delivery report (§6) and complete project report
   (§G) quote 12m +2.85%, 3m −2.66%, 1m −1.00%, trend 42.94 — from an
   earlier run (two `analytics_runs` exist for as_of 2026-12-18).
   Coordinator should correct those two documents; this audit does
   not edit them.
3. **Coverage labelling.** Daily-report section I prints
   `bars: 556836` with no stored-bars figure, inviting exactly the
   confusion this task was asked to resolve. Recommend printing
   stored bars, eligible bars, eligible ISINs, breadth universe and
   RS evaluated as five labelled lines.

## 8. Verdict

Counts reconcile exactly once definitions are applied; no silent
discards (4 quarantined bars and every filter exclusion are accounted
above). Remaining risks are definitional, not arithmetic: A/B+INE
heuristic universe, 200 stale RS names, analytics∩tradable mismatch,
and UNADJUSTED prices (see `phase3.1-corporate-actions.md`).
