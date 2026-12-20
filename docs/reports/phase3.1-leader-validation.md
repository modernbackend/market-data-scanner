# Phase 3.1 — Leader classification validation (Task E)
## Historical replay of STRONG/EMERGING/CONFIRMED/NEUTRAL/WEAK · 21 Dec 2026 · SHADOW_ONLY

**Headline:** the v1.0 labels separate the extremes (CONFIRMED LEADER
best mean forward return, WEAK clearly worst) but are **not monotonic
in the middle** (STRONG and EMERGING underperform NEUTRAL at 60d on
mean, and every class has a negative median forward relative return).
CONFIRMED is far too broad to be selective (~216 stocks/formation,
25% of eligible). A tightened candidate
(`leader-classification-v2.0-candidate`, implemented alongside v1,
not replacing it) improves mean forward relative return by requiring
material intermediate RS + higher score + complete evidence — while
several intuitive "hot leader" gates (above EMA20, relative volume,
acceleration) were **tested and rejected** because the stocks they
excluded outperformed. Sector-relative validation is **UNAVAILABLE**
(no sector index/membership history; not approximated). RS/labels
alone never issue a BUY.

Benchmark: **BSE A/B-group equal-weight proxy (unadjusted, winsorised
±20%; NOT a NIFTY index)**. Prices UNADJUSTED (split/bonus distortion
possible). V1 config/ranking/risk/schedules untouched; no orders/broker.

## 1. Replay design (point-in-time, no look-ahead)

Same walk-forward as the calibration report: 15 formations every 5
sessions, 2026-06-09 → 2026-09-17 (session indices 126–196 of 259),
824–875 liquidity-eligible stocks per formation (price ≥ ₹20, median
20d turnover ≥ ₹50 lakh, traded on formation date), 12,867
stock-observations. Classification at each formation uses only
features from bars ≤ formation date (RS 1m/3m/6m vs proxy, acceleration,
EMA20/50, distance from available-window high, relative volume,
sessions, liquidity). 12m RS does not exist at these formations.
Forward outcomes over 5/10/20/60 sessions: absolute and
benchmark-relative return (pp), MFE/MAE from forward high/low vs
formation close, close-based max drawdown and trough after
classification, failure rates, false-breakout rate, and label
persistence at +21/+63 sessions. Forward windows overlap across
formations (5-session spacing) — counts are observations, not
independent bets; unique-stock counts are given. Regime context:
14/15 formations BULLISH, 1 SIDEWAYS, none BEARISH/STRESS — this is
bull-phase validation only.

Definitions: *failure* = forward 20d benchmark-relative return < 0
(also reported: absolute 20d < −10%). *False breakout* = classified
within 10% of its high and, within 20 sessions, closes ≥10% below
formation close before closing ≥5% above it (close-based).

Average class sizes per formation (v1): CONFIRMED 215.5, STRONG 45.8,
EMERGING 63.4, NEUTRAL 176.7, WEAK 356.3. Note CONFIRMED ≫ STRONG —
the naming implies the opposite selectivity.

## 2. Forward outcomes by v1.0 class

Mean / median benchmark-relative return (pp), hit rate = % beating proxy:

| Class | Obs (unique) | 5d | 10d | 20d | 60d | Hit 20d/60d |
|---|---|---|---|---|---|---|
| CONFIRMED LEADER | 3,233 (604) | +0.18/−0.33 | +0.42/−0.43 | **+0.47/−1.04** | **+2.67/−0.75** | 44.9% / 48.6% |
| STRONG LEADER | 687 (326) | +0.29/−0.41 | +0.27/−0.65 | −0.19/−2.20 | −0.47/−3.15 | 42.9% / 41.4% |
| EMERGING LEADER | 951 (460) | −0.18/−0.56 | −0.30/−0.95 | −1.00/−1.80 | −1.76/−4.53 | 41.8% / 39.5% |
| NEUTRAL | 2,651 (808) | −0.05/−0.56 | −0.12/−0.98 | −0.37/−2.12 | −0.79/−3.26 | 40.5% / 42.8% |
| WEAK | 5,345 (765) | −0.29/−0.71 | −0.67/−1.36 | −1.22/−2.35 | −3.33/−5.26 | 35.6% / 35.6% |

Absolute mean returns tell the same story (20d/60d): CONFIRMED
+0.95%/+1.28%, STRONG +0.44%/−2.10%, EMERGING −0.22%/−3.03%,
NEUTRAL +0.13%/−2.76%, WEAK −0.80%/−4.71% — forwards ran into the
Oct–Dec fade, so even leaders barely made money absolutely; the
relative ordering is the signal.

Risk/path (mean, 20d / 60d):

| Class | MFE | MAE | Max drawdown after class. | Trough | Failure rel20<0 | Abs20<−10% | False breakout (near-high n) |
|---|---|---|---|---|---|---|---|
| CONFIRMED | +11.2/+19.6 | −8.0/−14.4 | −10.1/−19.4 | −6.2/−12.7 | 55.1% | 14.1% | 18.4% (3,233) |
| STRONG | +12.0/+18.8 | −8.1/−15.4 | −11.0/−21.2 | −6.4/−13.7 | 57.1% | 15.0% | 18.2% (314) |
| EMERGING | +8.3/+13.2 | −6.7/−13.6 | −8.5/−17.4 | −5.4/−12.2 | 58.2% | 11.8% | 13.6% (588) |
| NEUTRAL | +9.3/+15.4 | −7.2/−14.8 | −9.0/−19.3 | −5.7/−13.4 | 59.5% | 12.2% | 15.1% (1,186) |
| WEAK | +7.5/+12.0 | −6.6/−14.1 | −8.2/−17.7 | −5.5/−12.9 | 64.4% | 9.9% | 9.9% (434) |

Interpretation:
- **CONFIRMED works directionally** (best mean at every horizon ≥10d,
  lowest failure rate) but is a wide, right-skewed basket: median
  stock still lags the proxy, 55% fail at 20d, average path drawdown
  −10% (20d) / −19% (60d), ~1 in 5 near-high confirmed leaders
  false-breaks. It is a research universe, not a buy list.
- **STRONG is mislabelled**: score ≥70 + RS3m>0 but failing
  confirmed's trend/structure tests; it underperforms CONFIRMED and
  even NEUTRAL at 60d, with the worst drawdowns. "Strong" currently
  means "high score, unconfirmed structure" — extended names.
- **EMERGING does not emerge** on average (−1.76pp at 60d, hit 39.5%).
  Acceleration from a weak base mostly continued to lag in this
  sample. Treat EMERGING as a watchlist label at best.
- **WEAK is the most reliable label** (worst returns, 64% failure) —
  consistent with the calibration finding that RS mainly identifies
  laggards to avoid. WEAK also has the *lowest* absolute crash rate
  (<−10%: 9.9%) because it is already beaten down / lower beta to the
  fade; relative and absolute risk differ.

### Persistence
Same label at +21 sessions: CONFIRMED 45.2%, WEAK 64.6%, NEUTRAL
22.7%, STRONG 8.7%, EMERGING 7.3%. At +63: CONFIRMED 28.8%, WEAK
49.9%, STRONG 5.0%, EMERGING 8.1%. Leader-family retention
(CONFIRMED/STRONG/EMERGING) at +21: CONFIRMED 49.3%, STRONG 34.4%,
EMERGING 31.2%. STRONG/EMERGING are transient states, not durable
classifications; CONFIRMED and WEAK are the only sticky labels.

## 3. Rule test: improving short-term RS + negative intermediate RS

1,659 observations had RS 1m > 0, acceleration > 0 and RS 3m < 0.
v1 classified them WEAK 703 / EMERGING 570 / NEUTRAL 386 —
**CONFIRMED 0**. Broadening to RS 3m < 0 *or* RS 6m ≤ 0 *or* missing
3m/6m (2,394 obs): still **CONFIRMED 0** under v1 (it already requires
RS3m>0 and RS6m>0). The rule holds in v1 and is hard-coded in the v2
candidate with a unit test (score 99 + hot short-term RS + negative
3m/6m ⇒ at most EMERGING; missing 3m/6m ⇒ cannot confirm — closing
the SHALPAINTS-style renormalisation hole where a missing-3m stock
scored 97.05).

Emerging split: EMERGING with RS3m<0 (570 obs) vs RS3m≥0 (381):
20d relative −0.83 vs −1.26pp, 60d −2.59 vs −0.50pp. Negative-
intermediate emergers bounce slightly better short-term but fade
worse by 60d — no evidence to promote them faster.

## 4. Tightening CONFIRMED: what was tested, rejected, adopted

Gate decomposition within v1 CONFIRMED (3,233 obs; pass vs fail mean
forward relative 20d/60d):

| Candidate gate | Pass n | Pass rel20/60 | Fail rel20/60 | Verdict |
|---|---|---|---|---|
| RS 3m ≥ +5pp | 2,976 | +0.49/+2.95 | +0.20/−0.54 | helps |
| RS 3m ≥ +10pp | 2,633 | +0.58/+3.19 | −0.01/+0.44 | helps |
| RS 3m ≥ +20pp | 1,853 | +1.08/+4.08 | −0.35/+0.83 | helps more (threshold-mining risk) |
| Score ≥ 75 | 2,527 | +0.60/+2.97 | −0.02/+1.60 | helps modestly |
| Sessions ≥ 126 | 3,225 | +0.47/+2.71 | −2.41/−15.12 (n=8) | completeness, keep |
| Above EMA20 | 2,964 | +0.38/+2.48 | **+1.43/+4.61** | **rejected** |
| Relative volume ≥ 0.7 | 2,619 | +0.30/+2.25 | **+1.16/+4.42** | **rejected** |
| Acceleration ≥ −5pp | 2,538 | +0.03/+1.74 | **+2.07/+6.13** | **rejected** |
| RS 1m ≥ 0 | 2,963 | +0.34/+2.51 | **+1.85/+4.36** | **rejected** |
| Distance from high ≥ −5% | 2,392 | +0.37/+2.97 | +0.74/+1.80 | mixed, keep v1 −10% |

A first "hot leader" tightening (above EMA20 + rel-vol ≥0.7 +
acceleration ≥−5 + RS1m ≥−5 + RS3m ≥5) was implemented and replayed:
its confirmed subset (1,871 obs) returned rel60 **+1.83pp** vs
**+3.83pp** for the v1-confirmed stocks it excluded, with higher
failure (57.6% vs 51.7%) and false-breakout (20.1% vs 16.2%) rates.
In this sample, pullback/decelerating confirmed leaders beat extended
ones — tightening on heat selects extension. Those gates are
therefore **off by default** in the candidate (available as opt-in
config), and this negative result is recorded so it is not
re-proposed from intuition alone.

**Adopted candidate** (`leader-classification-v2.0-candidate`,
`classify_leader_v2` in `rs_calibration.py`; v1 classifier unchanged
and still available): CONFIRMED requires **all** of —
trend: RS 3m ≥ +10pp, RS 6m > 0, above EMA50, score ≥ 75;
structure: within 10% of available-window high;
liquidity/completeness: liquidity gate passed, ≥126 sessions
(so 6m evidence exists), RS 3m/6m present.
RS3m ≥ +10 (not +20) is chosen as a materiality threshold rather
than the best-looking cut, to limit threshold mining.

Replay of adopted candidate vs v1 CONFIRMED:

| Group | Obs (/formation) | Rel 5d | Rel 10d | Rel 20d mean/med | Rel 60d mean/med | Failure rel20 | Abs20<−10% | False breakout | MaxDD 20d |
|---|---|---|---|---|---|---|---|---|---|
| v1 CONFIRMED | 3,233 (215.5) | +0.18 | +0.42 | +0.47/−1.04 | +2.67/−0.75 | 55.1% | 14.1% | 18.4% | −10.1% |
| **v2 candidate CONFIRMED** | **2,178 (145.2)** | +0.10* | +0.33* | **+0.64/−0.72** | **+3.25/+0.07** | **53.6%** | 15.2% | 19.8% | −10.4% |
| v1-confirmed excluded by v2 | 1,055 (70.3) | — | — | +0.11/— | +1.49/−2.11 | 58.4% | — | — | — |

(*5d/10d for v2 subset computed on the same replay; short-horizon
means are slightly lower — the improvement is a 20–60d effect.)
The candidate is more selective and better on mean/median relative
return and failure rate, but **not** safer path-wise (drawdown,
crash and false-breakout rates are similar or slightly worse —
stronger RS names are more extended). Even tightened, 145/formation
(~17% of eligible) is a universe, not a shortlist; further
selectivity should come from strategy-lab rules (entry/structure/
risk), not from ever-tighter RS gates fitted to this sample.

Other v2-candidate labels (same replay): STRONG 1,434 obs rel20
−0.22/rel60 +0.19pp; EMERGING 1,011 obs −0.93/−1.62pp; NEUTRAL
2,899 obs −0.25/−0.40pp; WEAK unchanged 5,345 obs −1.22/−3.33pp.
Ordering improves at the top (CONFIRMED ≫ rest) but STRONG/EMERGING
remain non-monotonic vs NEUTRAL.

## 5. Recommendations

1. Run `leader-classification-v2.0-candidate` in shadow alongside v1;
   do not replace v1 labels in stored snapshots/reports without an
   explicit version decision. Both classifiers remain in code.
2. Rename or demote in user-facing output: STRONG → "high-score
   unconfirmed", EMERGING → "watchlist (unproven)" — current names
   overpromise vs measured outcomes. (Naming change is a product
   decision; code labels unchanged here.)
3. Use WEAK/laggard avoidance as the primary RS application; use
   CONFIRMED (v2) as a research universe for strategy-lab entry
   rules with explicit risk controls, given −10%/−19% average path
   drawdowns and ~54% 20d failure rate.
4. Re-validate when adjusted prices, a real benchmark, sector data
   (currently UNAVAILABLE) and a bearish/stress regime sample exist.
   Sector-relative leader validation cannot be done until then.

## 6. Sample limits

15 overlapping formations, one mostly-bullish episode; BSE-only,
unadjusted prices, proxy benchmark; survivorship from backfilled
files; forward returns need trades at both endpoints; no costs/
slippage/circuit fills; MFE/MAE use high/low (unadjusted) while
drawdown/false-breakout are close-based. Class means are
right-skew-driven (medians negative throughout) — a handful of large
winners carry CONFIRMED's edge, so position-level risk management
matters more than the label.

## 7. Files

- `src/stock_intel/analytics/rs_calibration.py` — `classify_leader_v1`
  (reused unchanged), `classify_leader_v2` + `LeaderV2Config`
  (candidate, rejected gates opt-in/off by default).
- `tests/test_phase31_rs.py` — leader-rule tests incl. improving-short/
  negative-intermediate never confirms, missing-evidence cannot
  confirm, rejected gates do not block by default.
- Companion: `docs/reports/phase3.1-relative-strength-calibration.md`.
