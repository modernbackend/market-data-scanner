# Phase 3.1 — Corporate-action data audit (Task B, data side)
## 21 Dec 2026 · SHADOW_ONLY · detection evidence only — no prices adjusted

Adjustment-framework code is another agent's job. This report
provides the data evidence: what corporate-action (CA) data exists,
where unadjusted series are demonstrably discontinuous, and what must
be labelled unreliable until official CA data is ingested.

## 1. What CA data exists: none

```sql
SELECT COUNT(*) FROM corporate_actions;               -- 0
SELECT SUM(adjusted_close IS NOT NULL),
       SUM(delivery_qty IS NOT NULL) FROM ohlcv_bars; -- 0, 0
-- adjustment_status = 'UNADJUSTED' on all 1,279,952 bars
```

The `corporate_actions` table and parser exist (Phase 2,
fixture-tested) but no real CA file — split, bonus, dividend, rights,
demerger, or delivery — has ever been ingested. **Adjusted-price
status: UNADJUSTED everywhere.** Every return, EMA, 52-week high,
breadth and RS value in Phase 3 is computed on raw closes; the proxy
benchmark's ±20% winsorisation (77 cells clipped) dampens but does
not fix this.

## 2. Discontinuity detection (new code, detection only)

Added `src/stock_intel/analytics/corporate_action_discontinuities.py`
(`ca-discontinuity-detection-v1.0`) + `tests/
test_phase31_ca_discontinuities.py` (5/5 PASS, synthetic fixtures).
Method: session-adjacent bar pairs only (previous stored bar must be
the immediately preceding session; post-suspension jumps are counted
separately, never called CA); ratio = close/prev_close matched
within 3% (relative) of a known split/bonus/consolidation factor
(1/10, 1/6, 1/5, 1/4, 1/3, 0.4, 3/7, 1/2, 5/9, 0.6, 2/3, 0.75, 0.8,
1.25, 4/3, 1.5, 2, 3, 5, 10) with |return| ≥15%.

**Critical discriminator found during validation:** ratio 0.80 is
both a 1:4 bonus *and* a −20% lower-circuit crash. In the eligible
universe 108 of 132 close-ratio matches were factor 0.80, and 81% of
those fell >10% intraday (opened near prev_close, crashed during the
day) — circuits, not bonuses. On a genuine ex-date the exchange
resets the reference price, so the open already reflects the factor
and close/open is an ordinary intraday move. Hence two tiers:
`SUSPECT_CA_STRONG` (close ratio matches **and** |close/open−1| ≤10%)
and `SUSPECT_CA_WEAK` (close-only match; likely circuit/news, still
flagged). Volume ratio vs prior-20-session median is attached as
evidence, never a gate. The detector flags; it never adjusts, and a
flag is evidence, not proof — confirmation requires the official CA
record.

## 3. Results over stored BSE bars (259 sessions)

| Universe | Adjacent pairs | Strong suspects | Weak (close-only) | Large unexplained (>25%, no factor) | Non-adjacent large |
|---|---|---|---|---|---|
| All BSE bars (1,279,952; 8,855 ISINs) | 1,177,956 | **503 events / 319 ISINs** | 357 | 108 | 95 |
| Analytics-eligible A/B INE (556,836; 2,645 ISINs) | 549,272 | **41 events / 36 ISINs** | 91 | 18 | 122* |

\* Eligible-subset non-adjacent count exceeds all-bars because series
migration (A/B↔X/T) creates artificial gaps in the subset; use
all-bars detection for identity continuity, eligible for impact.

All-bars strong suspects by series: F 187, R 132, M 70, X 44, B 28,
A 14, G 12, XT 7, T 5, MT 2, E 2 — debt (F/G) and rights (R) price
steps dominate and are **not** equity splits/bonuses; equity-relevant
strong suspects are the A/B/X/XT/T/M subset. Eligible strong suspects
by factor: 1:4-bonus-like 20, 2-for-1/1:1 9, 1:3 2, 4:5 2, 3-for-1 2,
5-for-1 1, 1:2 1, 2:3 1, 5:1-like 1, 4:3 1, consolidation-like 1.
Tolerance sensitivity (eligible, strong): ±1% → 21 events/18 ISINs;
±2% → 29/24; ±3% → 41/36. (±5% is unusable: 1,060 matches as price
bands bleed into factor windows.)

Examples (eligible, strong; open gap confirms ex-date reset):
CAMS 2025-12-05 ₹3,956.40→₹775.80 (−80.4%, 5-for-1-like);
LALPATHLAB 2025-12-19 −50.2%; ECLERX 2026-03-13 −50.0% (ratio
0.50002); GRMOVER 2025-12-24 −67.2%; GOODLUCK 2026-08-21 −65.9%;
ZFCVINDIA 2026-06-24 −83.5% (volume 162× median);
**CHOICEIN 2026-12-18 −48.8% — a suspect ex-date on the snapshot day
itself**, directly distorting that day's breadth/adv-dec/RS.
Large-unexplained examples are demerger-like (VEDL 2026-04-30
−64.9%, METROPOLIS −75.9%, AIIL −78.5%, CUPID −77.2%): real
corporate actions whose ratio matches no simple factor — detection
by ratio alone will always miss these, plus all dividends and most
rights issues (small price effect).

## 4. Impact on Phase 3 outputs

- **34 of 2,454 RS-evaluated ISINs** and **13 of 830
  liquidity-eligible ISINs** carry a strong suspect discontinuity in
  the window; their 1m–12m returns/RS, EMA trend and distance-from-
  high are unreliable in the direction of the factor (a 1:1 bonus
  reads as a −50% crash that never happened). Leader/weak lists must
  be screened against the suspect list before any use.
- Breadth: each ex-date injects a false decliner (and false new low)
  on the day and distorts EMA50 membership for ~50 sessions after.
  With 41 strong events in 259 sessions this is a small but
  systematic downward breadth bias, concentrated on ex-dates.
- Proxy benchmark: winsorisation caps each event's contribution at
  −20% instead of e.g. −50%, but 77 clipped cells still drag the
  equal-weight mean; unwinsorised 12m is +3.51% vs +4.02% winsorised
  (benchmark report §4) — neither is the true adjusted figure.
- Backtests/strategy lab (Phase 4) must not run on these series
  unadjusted: splits fabricate −50% "losses" and stop-outs.

## 5. Required labelling + acquisition path

- Until official CA data is ingested and a tested adjustment
  framework exists: all prices **UNADJUSTED**; strong-suspect ISINs
  (36 eligible / 319 all-series) flagged **unreliable for
  return/RS/breadth**; weak suspects flagged for review. Detection
  output must never be used to *derive* adjustment factors silently
  — factors come from the official record, detection only prioritises
  verification.
- Acquisition: official CA files from BSE/NSE (corporate-action
  announcements/ex-date files) via the same manual-download +
  hash-provenance import as index data (automated NSE fetch is 403;
  BSE CA endpoints untested — manual first). Minimum fields: ISIN,
  action type, ex-date, record date, ratio/amount — the existing
  `corporate_actions` schema already carries these. Dividends needed
  separately if total-return series are ever claimed; price-return
  adjustment needs splits/bonuses/rights/demergers at minimum.
- Validation gate for adjusted series: every strong suspect in §3
  must be explained by an ingested CA record (or explicitly
  classified genuine), and adjusted overnight returns on ex-dates
  must fall inside the stock's price band.
