# Phase 3.1 — Data validation, quant calibration & Day Trader skill integration
## Validation report · 21 Dec 2026 · SHADOW/research only; broker deferred; no orders

Companion documents: phase3.1-data-reconciliation.md,
phase3.1-corporate-actions.md, phase3.1-benchmark-validation.md,
phase3.1-relative-strength-calibration.md, phase3.1-leader-validation.md,
phase3.1-sector-readiness.md,
../research/day-trader-skill-integration-assessment.md,
watchlist-governance-rca.md (separate fix commit `3ff0516`).

## 1. Data reconciliation — counts measure four different things
1,279,952 stored BSE bars / 8,855 ISIN identities (259 sessions, all
series; raw 1,279,956 = stored + 4 quarantined; duplicates 0,
missing-ISIN 0). 556,836 = analytics eligible-only load (series A/B,
INE ISINs) — report label corrected in interpretation. Breadth 2,368 =
eligible present 2026-12-18; RS 2,454 = eligible with ≥63 sessions
(includes 200 stale names, oldest last traded 2026-03-05 — gate/
disclose recommended). Liquidity-eligible 830 replicated exactly.
Two discrepancies documented, not forced: 2026-06-04 provenance orphan
run row (data complete); stale proxy returns in Phase 3 docs corrected
(proxy 3m −2.74%, 12m +4.02%, not −2.66%/+2.85%).

## 2. Corporate actions — UNADJUSTED, suspects flagged
corporate_actions table empty, adjusted_close/delivery NULL. Detector:
41 strong suspect events / 36 ISINs in eligible universe (13 inside
liquidity-eligible; CHOICEIN suspect ex-date = 2026-12-18). Ratio 0.80
mostly −20% circuit crashes, not bonuses — open-gap discriminator
applied. Adjustment framework implemented (raw preserved, explicit
PIT adjusted series with provenance); no series adjusted from detection
alone. Affected returns/EMA/ATR/RS unreliable until official CA data.

## 3. Benchmark — proxy only, official UNAVAILABLE
All official indices (NIFTY 50/100/200/500, Bank Nifty, sectors, VIX)
UNAVAILABLE (403, not bypassed); manual-import design specified.
BSE A/B equal-weight proxy validated: median 2,104 constituents/day,
contemporaneous membership, but severe skew (median constituent 12m
−41% vs proxy +4%) and weighting sensitivity (3m EW −2.74% vs
turnover-weighted +5.11%). Labelled breadth-like gauge only, never NIFTY.

## 4. RS calibration — robust-MAD candidate, default unchanged
Concentration is tanh saturation (top-30 span 2.11 pts). Five variants
walk-forward compared (15 formations, 12,867 obs): IC differences
within noise. Recommendation: `robust_mad` + 1/99 winsorisation as
`relative-strength-v2.0-candidate`, shadow-parallel only; v1.0 remains
default, Phase 3 results untouched. Bull-phase evidence only
(14 BULLISH + 1 SIDEWAYS formations).

## 5. Leader validation — WEAK reliable, middle labels not monotonic
CONFIRMED rel60 +2.67pp mean / −0.75 median, failure 55.1%; STRONG and
EMERGING underperform NEUTRAL at 60d. Improving-short-term +
negative-intermediate rule: 0 false CONFIRMED in v1 and v2.
`leader-classification-v2.0-candidate` adopted as candidate (rel60
+3.25/+0.07, failure 53.6%); "hot leader" tightening tested and
rejected. Still a universe, not a buy list. Sector-relative UNAVAILABLE.

## 6. Sector readiness — UNAVAILABLE
sector_rotation_status = UNAVAILABLE verified; PIT mapping design and
compliant acquisition path documented; no rankings manufactured.

## 7. Day Trader skill — concepts adapted, code independent
Upstream LICENSE verified MIT (Copyright (c) 2026 Jake Schincariol,
commit 3d0f4ef). 9 skills ADAPT (concepts), trader-broker and
trader-pelosi EXCLUDE. No upstream code copied; India-native modules
independently implemented: strategies/scanner, strategies/entry,
risk_v2/{exit_planner,risk_manager,position_sizer},
backtesting_v2/scenario_simulator (Time Machine), news, alerts,
fundamentals, corporate_actions, india foundation. Layout deviation:
risk_v2/backtesting_v2 because risk.py/backtest.py are live V1 modules.
V2 risk profile (0.5%/4) separate pending-approval; V1 default intact.

## 8. Watchlist governance (separate fix)
Real eligibility bias found and fixed in commit `3ff0516` — see
watchlist-governance-rca.md. Scheduler prompt wording remains the
largest residual channel; replacement wording in RCA, to apply via
cron update with schedule/delivery unchanged.

## 9. Tests
Before: V1 8/8, P1 10/10, P2 11/11, P3 8/8. After: same, plus
Phase 3.1 modules 15/15, RS calibration 9/9, CA discontinuities 5/5,
watchlist governance 10/10. All runnable without pytest.

## 10. Blockers / next
NSE/index/sector history (403, manual import), corporate-action +
delivery data, broker deferred, five audit conflicts undecided,
scheduler prompt governance wording, stale-RS gating, intraday data
source for live entry/ORB/alerts (EOD/shadow until approved).
Phase 4 strategy research only on validated data; no live signals
from unvalidated inputs.
