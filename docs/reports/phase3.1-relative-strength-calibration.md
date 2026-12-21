# Phase 3.1 — Relative-strength calibration (Task D)
## Score-concentration audit + 5-variant walk-forward · 21 Dec 2026 · SHADOW_ONLY

**Recommendation (evidence below):** adopt **robust cross-sectional
(median/MAD) scoring with 1%/99% quantile winsorisation of RS inputs**
as `relative-strength-v2.0-candidate`, run it in shadow **in parallel**
with v1.0, and do **not** switch the default yet. The case is primarily
distributional (it fixes the 95–98 bunching and is outlier-resistant on
unadjusted prices), not a proven alpha improvement: walk-forward
differences between variants are small relative to sample noise, and
picking the best-looking variant on 15 overlapping formations would be
overfitting. `relative-strength-v1.0` remains the default
(`DEFAULT_METHODOLOGY_VERSION` in code), Phase 3 historical results and
snapshots are untouched, and no V1 config/ranking/risk/schedule, order
or broker path is affected.

Benchmark throughout: **BSE A/B-group equal-weight proxy (unadjusted,
winsorised ±20%; NOT a NIFTY index)**. Prices are **UNADJUSTED** —
splits/bonuses can distort individual RS values (Section 3.4). Sector
data is **UNAVAILABLE**; no sector-relative RS is computed or implied.

## 1. Data and walk-forward design (no look-ahead)

- Stored BSE EOD: 259 sessions, 2025-12-01 → 2026-12-18. Eligible
  universe as in Phase 3 (series A/B, `INE%` ISIN, close > 0):
  556,836 bars, 2,645 ISINs.
- Replication check at 2026-12-18: Phase 3 counts reproduce exactly
  (2,454 evaluated ≥63 sessions, 830 liquidity-eligible). Phase 3's
  "last close" is the last *available* close; this study additionally
  requires the stock to have **traded on the formation date** (needed
  for honest forward returns), giving 2,254 evaluated / **826 eligible**
  at the final date. The 4-stock eligible difference is disclosed, not
  a discrepancy in Phase 3.
- Liquidity gate (point-in-time at each formation): price ≥ ₹20 and
  median 20-session turnover ≥ ₹50 lakh, exactly as v1.0.
- **Primary walk-forward:** 15 formations every 5 sessions,
  session index 126 (2026-06-09) → 196 (2026-09-17), so 1m/3m/6m RS
  exist and a full 60-session forward window fits inside stored
  history for every formation. 824–875 eligible stocks per formation,
  12,867 stock-observations. Features use bars ≤ formation date only;
  cross-sectional statistics (percentiles, medians, winsorisation
  quantiles) use that formation date's cross-section only; forward
  returns are (formation, formation+h] for h = 5/10/20/60, measured
  benchmark-relative (stock − proxy) in percentage points.
- **Overlap warning:** 5-session spacing with 20/60-session horizons
  means forward windows overlap heavily. Effective independent samples
  are far fewer than 15 (for 60d, roughly 2–3). A non-overlapping
  sensitivity (every 4th formation) is reported in Section 5.3.
  All ICs/spreads are descriptive, not significance-tested alpha.
- 12m RS is **missing at every formation** (needs 252 sessions; first
  possible at index 252). So the walk-forward scores renormalise
  without the 12m component (weight 15/135) — the evaluated score is
  not quite the final-date score, where 12m exists for most stocks.

## 2. Scoring variants compared

All variants share v1.0's component weights (RS 1m 25 / 3m 35 / 6m 25 /
12m 15, acceleration 15, above-EMA50 10, distance-from-high 10;
renormalised on available components) so the comparison isolates the
RS transform. Implementation: `src/stock_intel/analytics/rs_calibration.py`.

| Variant | Transform per RS horizon (cross-sectional) |
|---|---|
| `weighted_tanh_v1` | Phase 3 v1.0 unchanged: `50+50·tanh(RS/scale)`, scales 8/15/25/40pp |
| `percentile` | Rank percentile × 100 |
| `zscore_clipped` | (x−mean)/std, clipped ±3, mapped to 0–100 |
| `robust_mad` | (x−median)/(1.4826·MAD), clipped ±3, mapped to 0–100 |
| `volatility_adjusted_robust` | RS ÷ (63d realised vol × √(horizon/252)), then robust-MAD |

Winsorisation options (applied to RS/acceleration inputs before
scoring): none; quantile 0.5/99.5, 1/99, 2.5/97.5, 5/95; fixed cap at
3× or 2× the v1.0 tanh scale per horizon (e.g. 3m ±45pp / ±30pp).

## 3. Audit findings

### 3.1 Score concentration 95–98 is tanh saturation, by construction
At 2026-12-18 (826 eligible, traded): v1.0 median 54.1, p90 91.0,
p95 94.2, p99 97.3, max 97.86; **11.6% of eligible stocks score ≥90
and 4.5% ≥95; the entire top-30 spans only 95.75–97.86 (2.11 points)**
— matching the Phase 3 report (RATNAVEER 97.86 … MANAKCOAT 95.75).
Cause: a tanh component reaches 88.1 at 1× its scale, 98.2 at 2×,
99.75 at 3×. Top stocks have RS far beyond 2× scale on several
horizons (e.g. RS 6m +184pp and +217pp for the top two vs a 25pp
scale), so their components are all pinned near 100 and the score
cannot distinguish "very strong" from "extraordinary" — nor rank
reliably within the top-30. Any threshold like "score ≥95" therefore
selects a saturated blob (37 stocks), not a calibrated elite.

Cross-sectional variants spread the top out (final date):

| Variant | p90 | p95 | p99 | % ≥95 | Top-30 range | Top-30 overlap vs v1 |
|---|---|---|---|---|---|---|
| weighted_tanh_v1 | 91.0 | 94.2 | 97.3 | 4.48 | 2.11 | 30/30 |
| percentile | 89.1 | 92.2 | 95.7 | 1.57 | 3.87 | 27/30 |
| zscore_clipped | 76.3 | 83.1 | 91.7 | 0.24 | 10.76 | 19/30 |
| robust_mad | 84.6 | 90.9 | 95.6 | 1.45 | 5.63 | 24/30 |
| volatility_adjusted_robust | 84.2 | 90.0 | 94.1 | 0.48 | 4.88 | 18/30 |

Rank correlation with v1.0 is nevertheless 0.985–0.997 for all
variants: they mostly reorder the saturated top, they do not find a
different universe.

### 3.2 Extreme returns dominate the inputs
Eligible-universe RS quantiles at the final date: RS 3m median +2.6pp,
p95 +42.1pp, p99 +76.5pp; RS 6m median +1.0pp, p95 +73.8pp,
p99 +123.4pp. The distribution is extremely right-skewed (a minority
of huge winners vs a flat median stock). Mean/std (z-score) transforms
are therefore contaminated by the tail they are trying to measure;
median/MAD is not. This — not backtest ranking — is the main argument
for the robust variant on unadjusted data.

### 3.3 Missing periods inflate scores through renormalisation
Final date, eligible: RS missing for 1m in 2 stocks, 3m in 15, 6m in
60, 12m in 73 (evaluated universe: 66/173/318/348). Because v1.0
renormalises weights over available components, a stock missing its
3m RS can still score at the top: SHALPAINTS (97.05, rank 13),
MENONBE (96.45) and DIACABS (96.29) are in the Phase 3 top-30 with
**no 3m RS at all** (not traded at the 3m lookback endpoint / recent
listing), classified NEUTRAL only because classification separately
requires RS 3m. Score and classification thus tell different stories.
Fix in candidate usage: always report `score_coverage` (available
weight/135, now returned by the calibration code) alongside score,
and never rank missing-intermediate-horizon stocks in leader lists
(leader v2 candidate enforces this; see leader report). In the
walk-forward, missingness was 3m 1.2%, 6m 3.0%, 12m 100% of
observations.

### 3.4 Corporate-action distortion (unadjusted prices) is real but bounded
Across 549,272 A/B stock-days: 5,458 moves >10%, **77 moves >20%,
30 down-moves >40%**, 15 in the −45%…−55% split-like band. Largest
down-moves are plainly corporate actions, not crashes (e.g.
ZFCVINDIA −83.5% 2026-06-24, CAMS −80.4%, CUPID −77.2%,
METROPOLIS −75.9%); up-moves cap at the +20% circuit, so the
distortion is asymmetric — unadjusted RS is biased *down* for stocks
that split/bonused inside the lookback, and their EMA/dist-from-high
are also wrong. Sensitivity: rebuilding prices from daily returns
clipped at ±20% (a crude dampener, **not** a corporate-action
adjustment — it also clips genuine moves) changes 7 of the final
top-30 (overlap 23/30). No final top-30 stock had a >20% daily move
in its last 126 sessions, so the current top list is not obviously
CA-contaminated, but mid-rank RS values around split dates are
unreliable until adjusted prices exist. Winsorising RS inputs
(Section 6) mitigates tail influence; it does not fix a split.

### 3.5 Liquidity gate is doing heavy lifting; threshold is not magic
Only 826/2,254 evaluated (37%) pass ₹50 lakh/₹20. Ineligible stocks
score much lower on average (median 34.6 vs 54.1) but include
96.6-scoring names the gate correctly keeps out of leader lists.
Threshold sensitivity (final date): ₹10 lakh → 1,290 eligible,
top-30 overlap 28/30; ₹25 lakh → 1,041, 29/30; ₹1 crore → 633, 27/30;
₹2.5 crore → 381, 18/30. The top-30 is fairly stable around the
current gate; raising it to ₹2.5 crore would change the list
materially and shrink the universe to large-turnover names. No
evidence here to move the ₹50 lakh gate.

### 3.6 Benchmark sensitivity is the largest single fragility
The proxy choice moves scores more than the scoring variant does.
Final-date proxy returns under alternative constructions (all
labelled proxies, none is NIFTY):

| Proxy | 1m | 3m | 6m | 12m | Median \|score shift\| vs base | Top-30 overlap |
|---|---|---|---|---|---|---|
| Base: equal-weight mean, winsor ±20% | −0.93 | −2.74 | −1.35 | +4.02 | — | 30/30 |
| Equal-weight mean, no winsorisation | −0.95 | −2.82 | −1.50 | +3.51 | 0.12 | 30/30 |
| Equal-weight mean, winsor ±5% | −2.50 | −7.13 | −10.54 | −16.16 | 6.95 | 25/30 |
| Median stock return, winsor ±20% | −5.44 | −14.82 | −26.09 | −41.05 | 17.18 | 22/30 |
| Turnover-weighted (lagged), winsor ±20% | −1.00 | +5.11 | +9.51 | +15.70 | 5.38 | 25/30 |

The median BSE A/B stock fell ~41% over the year while the
equal-weight mean rose 4% — breadth was poor and a winner tail carried
the mean. RS *ranks* on a single horizon are invariant to the
benchmark (subtracting a constant), but v1.0's nonlinear tanh +
multi-horizon weights turn benchmark level shifts into score and
top-30 changes. Cross-sectional variants reduce this sensitivity
(their transform re-centres each horizon), which is a further argument
for them while the benchmark is a proxy. Until a real index history
exists, RS levels must be read as "vs this labelled proxy", never as
market-relative truth.

## 4. Walk-forward results (15 formations, overlapping)

Mean per-formation Spearman IC (score vs forward benchmark-relative
return) and top-minus-bottom decile spread (pp):

| Variant | IC 5d | IC 10d | IC 20d | IC 60d | Spread 20d | Spread 60d | Top decile 20d/60d | Bottom decile 20d/60d |
|---|---|---|---|---|---|---|---|---|
| weighted_tanh_v1 | 0.010 | 0.035 | 0.039 | 0.092 | +1.52 | +7.16 | +0.29 / +2.08 | −1.23 / −5.08 |
| percentile | 0.009 | 0.033 | 0.037 | 0.092 | +1.49 | +7.22 | +0.14 / +1.76 | −1.35 / −5.47 |
| zscore_clipped | 0.016 | 0.041 | 0.044 | 0.099 | +2.06 | +8.30 | +0.68 / +2.98 | −1.38 / −5.33 |
| robust_mad | 0.014 | 0.039 | 0.043 | 0.097 | +1.85 | +7.76 | +0.56 / +2.53 | −1.30 / −5.23 |
| volatility_adjusted_robust | 0.013 | 0.039 | 0.041 | 0.094 | +1.74 | +7.82 | +0.53 / +3.43 | −1.21 / −4.40 |

Reading:
- Signal is weak at 5d (IC ≈ 0.01), modest at 20d (≈0.04), strongest
  at 60d (≈0.09–0.10, positive in 13–14 of 15 formations). RS here is
  a 1–3 month tilt, not a short-term timing signal.
- Most of the spread comes from the **bottom** decile underperforming
  (−5.1 to −5.5pp at 60d) rather than the top decile outperforming
  (+1.8 to +3.4pp). The score's clearest use is avoiding laggards.
- All cross-sectional variants beat v1.0 tanh on IC/spread; z-score is
  nominally best, robust-MAD a close second, percentile worst of the
  new variants (discarding magnitude hurts), volatility-adjusted has
  the best top-decile 60d (+3.43pp) but lower IC and the most
  different top-30 (18/30 overlap) — its 63d vol estimate on
  unadjusted prices is itself noisy.
- Differences of 0.001–0.006 IC between z-score and robust-MAD are
  well within noise for ~15 overlapping formations. **Do not pick
  z-score because it looks best**; its mean/std are exactly what
  split artefacts and winner-tail skew corrupt (Section 3.2/3.4).

### Rank stability (formation → +5 sessions)
Spearman of scores: v1 0.872, percentile 0.871, z-score 0.883,
robust 0.882, vol-adj 0.882. Top-30 overlap after 5 sessions: v1
43.8%, percentile 46.9%, z-score 53.3%, robust 49.5%, vol-adj 48.6%.
Even the most stable variant turns over ~half the top-30 in a week —
top-30 membership is churny; treat it as a watchlist, not a portfolio.

### Monotonicity across deciles (mean forward relative return by decile)
60d decile means are broadly increasing for all variants (decile
Spearman 0.93–0.95; 5–7 of 9 steps positive), with a recurring dip in
decile 4 and the top decile sometimes below decile 9 under v1/
percentile (saturation / extension). Robust-MAD 60d deciles:
−5.23, −2.89, −2.56, −3.66, −1.37, +0.03, −0.99, +1.25, +2.26, +2.53
(monotonic top end). 20d monotonicity is weaker (decile Spearman
0.83–0.92). The score orders the extremes far better than the middle.

### Calibration by regime
Regime engine (`regime-v1.0`, proxy benchmark, point-in-time breadth)
labelled 14/15 formations **BULLISH** (composite 60–77) and 1
(2026-09-17) SIDEWAYS (55.3). There is **no BEARISH or
HIGH_VOLATILITY_STRESS formation** in the evaluable window, so regime
calibration is one-regime evidence only. Within BULLISH formations,
20d IC: v1 0.042, percentile 0.041, z-score 0.048, robust 0.046,
vol-adj 0.045 (spreads +1.7 to +2.2pp). The single SIDEWAYS formation
had negative IC for every variant (−0.008 to −0.012) — one observation,
but a reminder that the measured edge is a bull-phase momentum effect
until proven otherwise. Proxy-trend segmentation (above EMA50 +
positive 3m) gives identical grouping here.

### Non-overlapping sensitivity
Every-4th formation (2026-06-09, 07-08, 08-05, 09-02): 20d IC v1
0.043 / robust 0.047 / z-score 0.048; 60d IC v1 0.109 / robust 0.112 /
z-score 0.114, spreads +8.0/+8.8/+9.6pp. Same ordering, slightly
stronger — the result is not purely an overlap artefact, but 4
formations is still a tiny sample.

## 5. Winsorisation threshold effects

Applied to RS inputs; walk-forward 20d/60d IC and spread, final-date
top-30 overlap vs unwinsorised same family:

| Setting | v1 IC20 / spread20 | v1 IC60 | Robust IC20 / spread20 | Robust IC60 / spread60 | Final top-30 overlap (v1 / robust) |
|---|---|---|---|---|---|
| none | 0.039 / +1.52 | 0.092 | 0.043 / +1.85 | 0.097 / +7.76 | — |
| quantile 0.5/99.5 | 0.039 / +1.52 | 0.092 | 0.043 / +1.87 | 0.097 / +7.77 | 30 / 30 |
| quantile 1/99 | 0.039 / +1.52 | 0.092 | 0.043 / +1.92 | 0.097 / +7.86 | 30 / 30 |
| quantile 2.5/97.5 | 0.039 / +1.53 | 0.092 | 0.043 / +1.95 | 0.098 / +8.04 | 30 / 30 |
| quantile 5/95 | 0.039 / +1.57 | 0.092 | 0.044 / +1.97 | 0.098 / +7.96 | 28 / 27 |
| fixed cap 3× scale | 0.039 / +1.54 | 0.092 | 0.043 / +1.86 | 0.097 / +8.04 | 30 / 30 |
| fixed cap 2× scale | 0.039 / +1.64 | 0.092 | 0.043 / +1.99 | 0.098 / +7.95 | 28 / 24 |

Winsorisation barely matters for v1 (tanh already saturates the tail
— which is the problem, not the cure). For robust-MAD, mild
winsorisation (1/99 to 2.5/97.5) slightly improves spread with zero
top-30 disruption at the final date; aggressive 5/95 or 2× caps start
creating ties at the cap and churn the top-30. **1/99 quantile** is
the conservative choice: it trims split-artefact-scale inputs without
reordering genuine leaders.

## 6. Recommendation and versioning

1. **`relative-strength-v2.0-candidate` = robust_mad + 1/99 quantile
   winsorisation**, same weights/gates as v1, always reported with
   `score_coverage`. Implemented in `rs_calibration.py`
   (`score_cross_section(..., variant="robust_mad", winsorise="quantile")`);
   candidate scores are stamped with the candidate version string.
2. **Not the default.** `DEFAULT_METHODOLOGY_VERSION` remains
   `relative-strength-v1.0`; no caller is switched by this change,
   Phase 3 snapshots/reports are not rewritten. Promotion needs an
   explicit decision after shadow-parallel running, ideally with
   adjusted prices and a real benchmark.
3. Rationale is distributional robustness (top-30 spread 5.6 vs 2.1
   points, %≥95 1.45 vs 4.48, median/MAD immune to split tail,
   reduced benchmark-level sensitivity) with walk-forward performance
   at least as good as v1 — not a claim that robust-MAD is the
   "best" variant; z-score's nominal edge is within noise and its
   estimator is the most fragile on this data.
4. Report score **percentile-within-eligible** alongside the raw
   candidate score for human readability; do not reuse v1 thresholds
   (65/70/95) on the candidate scale without recalibration.

## 7. Sample limits (read before acting on any number above)

259 sessions total; 15 overlapping formations in one mostly-bullish
episode (Jun–Sep 2026 formations, forwards into Dec 2026); BSE-only;
unadjusted prices; proxy benchmark; survivorship = instruments present
in backfilled files; 12m component untested in walk-forward; no
transaction costs, slippage or circuit-limit fill modelling; forward
returns require trading at both endpoints (delisted/suspended names
drop out, flattering results). Nothing here validates RS as a buy
signal — consistent with Phase 3, RS alone never issues a BUY.

## 8. Files

- `src/stock_intel/analytics/rs_calibration.py` — versioned variants,
  winsorisation, concentration audit, leader-v2 candidate,
  walk-forward splits. V1 imported/reused, not modified.
- `tests/test_phase31_rs.py` — 9 tests (variants, winsorisation,
  no-look-ahead, leader rule, split integrity), runnable without pytest.
- Companion: `docs/reports/phase3.1-leader-validation.md`.
