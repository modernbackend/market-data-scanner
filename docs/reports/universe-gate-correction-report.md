# Universe-Gate Correction Report — 21 Dec 2026

Independent review (ChatGPT) found PR #2 still gated tradability on
NIFTY 200 membership, contradicting the intended broad-discovery
architecture. Corrected on `fix/watchlist-governance` only; Phase 3.1
(PR #3) separate, shadow-only, unchanged. Not merged, not deployed.

## Before

- `filters.apply_filters` flagged every symbol absent from
  `data/universe/nifty200.txt` as `outside NIFTY 200 universe`,
  `tradable=False`, ranked below all members.
- README/CHANGELOG preserved "NIFTY 200 universe / live universe".
- Fail-open: missing universe file silently returned an empty set
  (gate disabled, no warning); stale/unverified file under default
  `warn` still supplied membership that gated tradability.

## After (intended architecture)

1. Broad discovery across eligible NSE/BSE equity instruments
   (scanner consensus, instrument master, approved providers).
2. NIFTY 200 = benchmark/liquidity/quality **overlay only**:
   `in_nifty200`, `nifty200_overlay` (member/non-member/UNAVAILABLE),
   `filters.overlay_metrics()`; Section E prints overlay counts.
   Zero tradability effect, zero ranking bonus (ranking formula and
   weights unchanged; ranking never reads membership).
3. Uniform hard gates for every symbol: price floor, liquidity floor
   (avg-volume, else scanner-day proxy), minimum history, known
   suspension. Missing verification data remains a printed warning.
4. F&O eligibility separate metadata (`fno_eligible`); gates only when
   a strategy explicitly sets `filters.fno_required: true`
   (default false).
5. Ranking/signals across the resulting eligible universe;
   candidate universe = ranked tradable discoveries.
6. Dynamic monitoring unchanged; no permanent list, no symbol
   preference. Scanner `segment` labels in `config/scanners.yaml` are
   scanner definitions (discovery sources, methodology preserved),
   not eligibility gates.

## Fail-open findings and policy decision

- Missing file: was silent fail-open. Now explicit warning (or raise
  under `fail`), overlay UNAVAILABLE.
- Stale/unverified metadata: membership is now **not used at all**
  (empty set returned); previously `warn` still gated on it.
- Default `universe_stale_policy: warn` retained with justification:
  the overlay is non-gating, so continuing broad discovery with the
  overlay explicitly UNAVAILABLE is safe and honest; `fail` remains
  available for strict operation. Membership never overrides dynamic
  candidates and is never silently substituted.

## Regression tests (governance suite now 15)

- `test_11` qualifying outside-NIFTY-200 stock enters candidate universe.
- `test_12` non-qualifying member still rejected by uniform gates.
- `test_13` twin test: membership gives no ranking bonus.
- `test_14` five former symbols: identical data, identical treatment;
  removal changes nothing.
- `test_15` overlay metrics separately available; missing overlay
  file warns, membership unknown, tradability unchanged.
- Smoke `test_liquidity_overlay_flags` updated: illiquid non-member
  excluded by liquidity gate, explicitly not by membership.

## Preserved

V1 risk 0.75%/max 5, 2R gate, scanner methodology/weights, ranking
formula, schedules/delivery, manual execution, broker deferred, no
hardcoded symbols. Status register / complete project report ride the
Phase 3.1 manifest and were not modified in this governance change.
