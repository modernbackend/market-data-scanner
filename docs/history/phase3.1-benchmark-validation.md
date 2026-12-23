# Phase 3.1 — Benchmark validation (Task C)
## 21 Dec 2026 · SHADOW_ONLY · documentation/manual-import design only — no endpoint was retried

## 1. Identity preserved

The Phase 3 benchmark is, and remains, the **"BSE A/B-group
equal-weight proxy (unadjusted, winsorised +/-20%; NOT a NIFTY
index)"** (`snapshot.py:29-30` `PROXY_LABEL`, stamped on every run,
regime and RS row). It is never called NIFTY anywhere in code or
reports, and this validation does not rename or upgrade it. Real
index history in the DB: **none** — no index table, no index rows;
regime/RS run against the proxy or would return UNAVAILABLE.

Source hierarchy applied throughout: **official exchange/index
provider > licensed vendor > explicitly labelled proxy >
UNAVAILABLE**. Unofficial mirrors/scrapers (Yahoo/yfinance, GitHub
datasets, third-party APIs) are rejected as benchmark sources even
when convenient; they may at most cross-check a manually imported
official file, never substitute for it.

## 2. Official index-history sources (documentation review)

Access reality from Phase 2/3: automated fetch of NSE bhavcopy and
`ind_close_all` returned HTTP 403 from this runtime; provider stopped,
not retried, and **not retried for this task**. The compliant path is
manual download by the user in a browser (or a licence), then file
import with hash provenance — the same pattern as NSE bhavcopy
MANUAL_REQUIRED.

| Dataset | Official source | Form | Status / path |
|---|---|---|---|
| NIFTY 50/100/200/500, Bank Nifty, sector indices, India VIX — daily OHLC | NSE archives `ind_close_all_<DDMMYYYY>.csv` (one file/day, all published indices: name, date, OHLC, change, volume, turnover, P/E, P/B, div yield) | CSV per day | UNAVAILABLE here (403 on automated fetch); **manual download** of daily files, import per §3. ~259 files for the current window; a per-index history export (below) is less work for backfill |
| Per-index long history + Total Return Index | NSE Indices (niftyindices.com) historical-data reports per index (price + TRI variants) | CSV export per index/range | Preferred backfill route: one manual export each for NIFTY 50/100/200/500, NIFTY BANK, India VIX, and each sector index in `sector_rotation.EXPECTED_SECTORS`. TRI preferred for RS denominators if available consistently; price index acceptable if labelled |
| Index constituents + industry | NSE Indices constituent CSV per index (company, industry, symbol, series, ISIN), updated at semi-annual reviews (effective end-Mar/end-Sep) + factsheets (monthly, top weights/sector weights) | CSV/PDF | Manual snapshot at each review; feeds PIT membership (§3, sector report). Current list must never be backfilled over history |
| BSE indices (SENSEX, BSE 100/200/500, BANKEX, sectoral) | BSE index pages / S&P Dow Jones Indices BSE index data | Web export | Official alternative benchmark family; BSE automated file fetch works for bhavcopy, but index endpoints were not tested and must not be assumed — manual export first, one polite check only with approval |
| Licensed history | NSE Data & Analytics / DotEx, BSE data products, or a licensed vendor | Contract/API | Cleanest long-term route if manual files prove burdensome; needs user decision + terms check. Broker history (deferred) is another licensed route once a broker is chosen |
| India VIX specifically | Included in `ind_close_all` and NSE Indices history | CSV | Same manual path; until imported, regime volatility uses proxy realised vol only and lists VIX as missing |

Third-party documentation consulted for file formats/availability
only (not data): NSE Indices factsheet/methodology descriptions and
archive-format references found via web search 21 Dec 2026. File
layouts must be verified against the first real manually downloaded
file before parser code is trusted — treat every layout above as
verify-first.

## 3. Manual-import design (to implement when files exist)

1. **Drop zone + provenance:** user places files under
   `data/raw/manual/<source>/<YYYY-MM-DD>/`; importer records
   SHA-256, byte size, retrieval/download date, source URL or
   "manual download", and run id in `exchange_files` /
   `data_ingestion_runs` exactly like BSE bhavcopy. Raw files never
   redistributed.
2. **Schema:** new `index_bars(index_name, trading_date, open, high,
   low, close, volume, turnover, pe, pb, div_yield, variant
   PRICE|TRI, source, status, retrieved_at, run_id,
   PRIMARY KEY(index_name, trading_date, variant, source))` and
   `index_constituents(index_name, isin, symbol, industry,
   valid_from, valid_to, source, retrieved_at, status)` — the
   existing `sector_constituents_history` covers the sector subset.
3. **Validation gates before use:** parse must match expected columns
   exactly (fail loudly, list columns); trading dates must be a
   subset of known sessions with gaps reported, not filled; close>0,
   OHLC consistency quarantined like equity bars; duplicate
   (index,date) with different values = DISCREPANCY, both retained;
   index name normalised via an explicit alias table (e.g.
   "NIFTY BANK" vs "Bank Nifty"), never fuzzy-matched silently.
4. **Benchmark selection rule:** regime/RS take the highest-tier
   series covering the full lookback: official TRI > official price >
   licensed > labelled proxy > UNAVAILABLE. The label printed is
   always the actual series used; switching benchmark changes
   methodology version and invalidates comparison with proxy-era
   snapshots (digest/run provenance already records the label).
5. **No blending:** never splice proxy and index levels into one
   series; overlap period is for validation comparison only.

## 4. Proxy construction validation (stored data, 259 sessions)

Construction (`snapshot.py:111-122`): eligible bars (A/B, INE,
close>0; 556,836 bars, 2,645 ISINs) → date×ISIN close pivot →
daily returns winsorised at ±20% → equal-weight mean across ISINs
with a return that day → cumulated from 100. Replication from the DB
matches the daily report exactly: level 100.77; 1w −0.89%, 1m −0.93%,
3m −2.74%, 6m −1.35%, **12m +4.02%** (delivery/complete reports'
+2.85% is stale — see reconciliation §7.2).

- **Constituents:** present per day min 2,002 / median 2,104 / max
  2,374 (first day 2,036, last 2,368); return contributors median
  2,085.5/day. Median churn ≈19 entries and ≈20 exits per day
  (5,528 entry events, 5,196 exit events) — mostly non-trading days
  and group migration, not listings.
- **Rebalancing:** implicit daily equal-weight rebalancing (mean of
  daily returns). No cap weighting, no free-float, no dividend
  reinvestment, no corporate-action adjustment beyond ±20%
  winsorisation (77 cells / 77 ISINs clipped).
- **Survivorship / look-ahead:** membership is contemporaneous — an
  ISIN contributes only on days it has eligible bars, including 70
  ISINs absent from the current master snapshot and 277 whose last
  eligible bar predates the final day; 609 first appear after day 1;
  only 1,420 are present all 259 sessions. No future membership is
  applied, so classic survivorship bias is largely avoided *within
  the window*; residual bias: instruments that delisted before
  2025-12-01 are absent entirely, and eligibility uses each day's
  recorded series (point-in-time as stored). Retrieval-time PIT is
  not claimed (backfill retrieved after trading dates).
- **Skew — the decisive weakness:** eligible daily returns mean
  +0.007% vs median −0.173% (p1 −6.76%, p99 +9.66%, ~1% of
  stock-days beyond ±10%). Compounding the **median** constituent
  gives −41.1% over the window vs proxy +4.0% (12m basis): the
  equal-weight mean is carried by a right tail of small/mid caps.
  RS in pp against this proxy therefore flatters large liquid names
  and penalises typical ones in a way a cap-weighted index would not.
- **Sensitivity (same window, stored data):**

  | Variant | 1m | 3m | 12m |
  |---|---|---|---|
  | Proxy as built (EW, winsorised) | −0.93% | −2.74% | +4.02% |
  | EW, unwinsorised | −0.95% | −2.82% | +3.51% |
  | A-group only EW | — | −0.25% | level 101.41 |
  | Turnover-weighted (prev-day weights, winsorised) | −1.00% | **+5.11%** | level 112.63 |
  | Median constituent | −5.44% | −14.82% | −41.05% |

  Weighting choice alone swings 3m benchmark return by ~7.9pp
  (EW −2.74% vs turnover-weighted +5.11%) — larger than most RS
  signals being measured against it. Winsorisation effect is small
  (+0.5pp on 12m) because only 77 cells clip.

## 5. Verdict

- Proxy is **valid only as a labelled breadth-like equal-weight
  gauge** of A/B main-board stocks. It is not a market benchmark,
  not comparable to NIFTY 50/100/200/500 or SENSEX, and RS pp values
  against it must carry the label and this caveat.
- Benchmark status per index (NIFTY 50/100/200/500, Bank Nifty,
  sector indices, India VIX): **UNAVAILABLE** until official files
  are manually imported per §3 or a licence/broker route is approved.
  No unofficial substitution.
- Priority import order when the user can download: NIFTY 500 TRI
  (broad RS denominator matching the discovery universe), NIFTY 200
  (V1 universe), NIFTY 50, Bank Nifty, India VIX, then sector
  indices + constituent CSVs at each review date in the window.
