# Phase 3.1 — Sector readiness (Task F)
## 21 Dec 2026 · SHADOW_ONLY

## 1. Status: `sector_rotation_status = UNAVAILABLE`

Verified against stored data, not assumed:

- `sector_snapshots`: **0 rows**. `sector_constituents_history`:
  **0 rows**. No sector index bars exist anywhere in
  `data/market/market_data.db` (no index table at all).
- `relative_strength_snapshots`: sector blank on **830/830** rows per
  run — RS has no sector mapping either.
- Instrument master snapshot has **no sector/industry column**
  (23 columns: identity, listings, flags, universes, exclusions).
- `sector_rotation.score_sectors` with no closes returns
  `status: UNAVAILABLE`, empty rankings, explicit warning
  (`sector_rotation.py:81-90`) — correct behaviour, fixture-tested.
  The daily shadow report prints UNAVAILABLE for sections C/D/E and
  weakest sectors. **No sector ranking has been or should be
  fabricated** from symbol names, scanner categories, or third-party
  classifications without provenance.

## 2. Per-sector readiness table

Expected universe = `sector_rotation.EXPECTED_SECTORS` (official NSE
sector index names as published in `ind_close_all`). Source for every
row: NSE Indices official index history (manual export) for closes +
NSE Indices constituent CSV (industry column) for membership.
Coverage/membership/missing are identical for all rows today, stated
once here and repeated honestly per row: **sessions 0/259, members
known 0, missing = everything, quality = no data**.

| Sector index | Source (official) | Sessions stored | Membership (PIT) | Missing | Quality | Status |
|---|---|---|---|---|---|---|
| NIFTY BANK | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY FINANCIAL SERVICES | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY IT | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY AUTO | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY PHARMA | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY HEALTHCARE INDEX | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY FMCG | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY METAL | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY REALTY | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY ENERGY | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY INFRASTRUCTURE | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY PSU BANK | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY PRIVATE BANK | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY MEDIA | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY CONSUMER DURABLES | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |
| NIFTY OIL & GAS | NSE Indices manual export | 0 | none | closes + members | no data | UNAVAILABLE |

Note the overlap trap once data arrives: NIFTY BANK ⊂ FINANCIAL
SERVICES, PSU/PRIVATE BANK ⊂ BANK, PHARMA ⊂ HEALTHCARE, ENERGY vs
OIL & GAS — rankings across nested indices double-count; the report
must disclose nesting or rank a non-overlapping set.

## 3. Point-in-time sector mapping design

Two distinct mappings, never conflated:
**(a) index membership** (which ISINs were in which sector index,
when) and **(b) industry classification** (each ISIN's industry).
Both come from the same official constituent CSVs (company, industry,
symbol, series, ISIN) snapshotted at each semi-annual review
(effective end-Mar/end-Sep) plus any interim change announcements.

- Storage already exists: `sector_constituents_history(sector, isin,
  symbol, valid_from, valid_to, source, retrieved_at, data_status)`.
  Add the same shape for industry: `instrument_industry_history(isin,
  industry, valid_from, valid_to, source, retrieved_at, data_status)`
  (design only; not created by this audit).
- Ingestion rules: each manually downloaded constituent file is
  hashed and retained; `valid_from` = review effective date (not
  download date — download date goes in `retrieved_at`); a member
  disappearing from the next snapshot closes `valid_to` the session
  before the new effective date; rows are never deleted or rewritten.
  **Today's membership must never be backfilled over history** — if
  only the current list is obtainable, membership is valid from its
  effective date forward and sector breadth/leading-stock history
  before that stays UNAVAILABLE (index closes alone still allow
  sector RS/momentum scoring, with breadth/leading-stock factors
  reported missing and coverage renormalised, as the engine already
  does).
- Classification changes (industry reclassification at reviews) are
  new validity intervals, not edits.
- Coverage accounting per sector per date: members known / index
  constituent count from factsheet, members with eligible bars,
  members tradable-flagged. Publish these with any ranking.

## 4. Compliant acquisition path

1. User manually downloads from NSE Indices: per-index history
   exports for the 16 sector indices (+ broad indices/VIX per
   benchmark report) and constituent CSVs for NIFTY 500 (industry
   mapping for the broad universe) and each sector index, current
   plus review-date snapshots covering 2025-12-01→present if
   available. No automated fetching against the 403; no unofficial
   mirrors as source of record.
2. Import via the manual-import design in
   `phase3.1-benchmark-validation.md` §3 (hash, provenance,
   column-exact parse, quarantine, discrepancy retention).
3. Alternative if manual files are impractical: licensed NSE Data &
   Analytics/DotEx feed or broker history after broker selection —
   user decision, terms checked first.
4. BSE sectoral indices (BANKEX, BSE IT, etc.) are an official
   fallback family, but mixing NSE membership with BSE index closes
   (or vice versa) is prohibited; pick one family per run and label it.

## 5. Gates before status may leave UNAVAILABLE

- ≥126 sessions of official closes for a sector (63 minimum for a
  PARTIAL label with 3m factors only), gaps reported not filled.
- Benchmark is an official index (not the proxy) for sector RS pp,
  or RS is explicitly labelled vs proxy.
- Membership PIT coverage disclosed; breadth/leading stocks only
  where membership validity covers the date.
- Nested-index disclosure in output.
Until then: **UNAVAILABLE**, engine fixture-tested only.
