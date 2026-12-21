# Watchlist Governance RCA — monitoring vs discovery separation

Date: 21 Dec 2026. Scope: V1 live system in this repo (08:30 pre-market
report + 5-min intraday monitor, schedules unchanged), config, docs, and
the scheduler prompts that drive the live runs. Historical reports were
not rewritten. No broker/order code touched.

## Headline

**Yes, there was real bias — but not in ranking/consensus maths.** The
five monitored symbols (GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO) had
no score boost anywhere in aggregation/ranking/signals/sizing/backtest
code. The bias was in **coverage and eligibility**:

1. **Signal generation was watchlist-only.** `cli._signals_from_levels`
   iterated `profile["permanent_watchlist"]`, so from a levels file only
   monitored symbols could ever receive a signal, a quantity, a Section G
   row, or a prediction-log entry — even though its own docstring said
   "ranked symbols present in a levels file". In the Fri 18 Dec 2026
   levels file (16 symbols) the other 11 candidates (360ONE, BIOCON,
   CIPLA, INDUSINDBK, ITC, KOTAKBANK, LT, MRF, SUNPHARMA, TATACONSUM,
   YESBANK) were silently discarded. A monitored symbol absent from
   discoveries could also still get a signal (default score 50).
2. **Intraday tracking cap could displace consensus names.** One shared
   `max_tracked_symbols: 25` cap, with monitored symbols listed first in
   both config and scheduler prompt ("permanent … plus top consensus …
   capped at config max_tracked_symbols"): up to 5 consensus candidates
   could be silently pushed out. No code enforced the cap — the
   scheduler-prompt agent applied it — so ordering was prompt-defined.
3. **Report attention displacement.** Section E ("Permanent Watchlist",
   always all five) sat before Section F, whose default text said best
   opportunities were "derived from Sections C–E" — formally feeding
   monitoring coverage into opportunity selection. The 08:30 scheduler
   prompt likewise instructed "Analyse permanent 5 + top candidates"
   with full technicals/fundamentals/news for the five: deeper research
   coverage (hence potentially richer fundamentals/news score inputs)
   for monitored symbols than for equally-ranked discoveries.
4. **Hardcoded symbol logic.** `extended = sym == "BSE"` (a 18 Dec 2026
   observation) was baked into the generic levels→signals path, and
   `_snapshots_from_levels` assumed `trend="uptrend"` for every levels
   symbol regardless of its EMA data.

Discovery itself (scanner ingestion/aggregation) was independent and
market-wide; the monitored five happened to be genuine top common names
on 18 Dec 2026 (BSE/GROWW tied top, 5 scanners/4 categories), which is
why the bias was not obvious from that day's output.

## Forensics

### Blame / origin

Every watchlist line traces to the Phase 0 baseline commit, the first
commit in this repo (the V1 build was pre-git):

```
6319e43 Muse <muse@localhost> 2026-12-20 18:20:21 +0000
        Phase 0 baseline: V1 stock intelligence as audited 20 Dec 2026
```

`git blame` on README.md:6-7 ("Permanent watchlist (always reported):
GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO"), config/profile.yaml:11
(`permanent_watchlist`), config/intraday.yaml:25-28 (`watchlist.permanent`
+ `max_tracked_symbols: 25`), src/stock_intel/cli.py:66
(`for sym in profile["permanent_watchlist"]`), cli.py:70
(`extended = sym == "BSE"`), src/stock_intel/report.py:66-77 (Section E)
— all `^6319e43`, author **Muse** (the AI). All six commits in the repo
are authored by Muse; there is no human-authored commit, so git cannot
attribute any line to the user personally.

Evidence on intent, stated only as far as it goes:

- `config/profile.yaml` header: "the user — trading profile (stated
  20 Dec 2026)", and the recorded profile from that day lists a
  "permanent watchlist always in reports: GROWW, BSE, KALYANKJIL,
  BANKBARODA, MEESHO" alongside capital/risk/universe — i.e. the
  **symbols and the always-reported instruction came from the user's
  20 Dec selected-stocks/permanent-watchlist instruction** (the five
  were that day's top scanner-common names).
- `docs/scanner-audit-2026-12-20.md`: "Permanent watchlist … always
  reported, scanner presence or not" under "What did not change".
- Nothing in the repo records an instruction to give the five ranking,
  consensus, signal or sizing preference. The mechanisms that created
  preference in effect — watchlist-only signal iteration, the shared
  25-symbol cap ordered watchlist-first, Section F deriving from
  Section E, hardcoded BSE extension — were **AI implementation
  interpretation** of "always reported", conflating monitoring coverage
  with candidate eligibility. That conflation is the root cause.

### Dependency map (before fix)

Who read the watchlist: `cli.py` (signals, sample trend, report call),
`report.py` (Section E parameter), `config/profile.yaml`,
`config/intraday.yaml`, README, scanner-audit doc, n8n doc, and the two
scheduler prompts (below). Who must not, and did not: `aggregate.py`,
`ranking.py`, `filters.py`, `signals.py`, `risk.py`, `backtest.py`,
`ingest.py`, `instruments.py` — grep for
`watchlist|pinned|preferred|priority|favourite|favorite|permanent` and
the five symbols across src/config/docs/reports/tests returned no hits
in those modules (BSE appears only as the exchange name). The leak was
at the orchestration layer (cli/report/prompts), not the maths layer.

### Impact assessment (proven by code trace)

| Area | Bias? | Evidence |
|---|---|---|
| Discovery (scanner ingest/aggregate) | No | `aggregate.py` groups whatever scanners returned; monitored symbols absent from results are never added. |
| Ranking/scoring | No direct boost | `ranking.py` has no symbol-specific logic; identical inputs score identically (regression test 01). Indirect: levels-file snapshots (trend/momentum inputs) only existed for levels symbols, and trend was assumed "uptrend" — a coverage bias favouring whichever symbols the research step put in the levels file, in practice anchored on the five. |
| Consensus | No | Frequency/breadth from scanner results only; per-scanner weights only. |
| Signals | **Yes — eligibility** | Watchlist-only iteration in `_signals_from_levels`; non-monitored candidates could not get signals/quantities/prediction-log entries via the CLI levels path; absent monitored symbols could (score default 50). `make_signal` itself is symbol-blind. |
| Sizing | No formula bias; **yes via eligibility** | `risk.py` is symbol-blind, but quantities were only computed for watchlist signals. |
| Backtest | No | `backtest.py` takes caller-supplied signals/universe; no watchlist reference. (Caveat: backtesting only watchlist-generated prediction-log signals would inherit the eligibility bias — the log was the biased artefact.) |
| Report Section E/F | **Yes — attention/derivation** | E always all five before F; F default "derived from Sections C–E". Section C top-20 itself was never displaced. |
| Intraday cap (25) | **Yes — displacement possible** | Shared cap, watchlist listed first in config + prompt; up to 5 consensus names displaceable. No code enforced ordering. |
| Scheduler prompts | **Yes — research-depth/attention** | 08:30 prompt: "Permanent watchlist always included even if absent from scanners", step 4 "Analyse permanent 5 + top candidates" (full technicals/fundamentals/news), Section E "all five always". Intraday prompt: "permanent GROWW… plus top consensus…, capped at config max_tracked_symbols", digest includes "watchlist events". Both also correctly state market-wide scope. |

## Corrective changes (this fix)

Four concepts separated in code, config and docs:
**discovery_universe** (market-wide, independent) / **tradable_universe**
(gate-passing discoveries) / **candidate_universe** (ranked tradable
discoveries, signal-eligible) / **monitoring_coverage** (reporting only).

- `config/monitoring_coverage.yaml` (new): the five symbols,
  `reason: user-requested monitoring`, `no_preference` /
  `no_ranking_boost` / `no_consensus_boost` / `no_signal_privilege` /
  `no_sizing_privilege` / `no_backtest_inclusion_privilege` flags.
- `src/stock_intel/monitoring.py` (new): sole reader of the monitoring
  list; fallback to deprecated `permanent_watchlist` /
  `watchlist.permanent` keys; `select_tracked_symbols` with separate
  caps (candidates first in rank order, monitoring in addition).
- `src/stock_intel/universes.py` (new): concept definitions +
  `candidate_symbols(ranked)` (tradable, rank order).
- `src/stock_intel/cli.py`: signals now built for the candidate universe
  present in the levels file (rank order; non-tradable and
  absent-from-discovery symbols get none); extended flag data-driven
  (`extended` column, else ≥8% day move — BSE on 18 Dec still flags via
  its +9.21%); snapshot trend derived from close vs EMA20/EMA50 instead
  of assumed uptrend; monitoring list loaded only for Section E.
- `src/stock_intel/report.py`: Section E renamed "Monitoring Coverage
  (reporting only, no preference)", explicitly separate from
  discoveries/opportunities; absent monitored symbols show
  `NO SETUP / DATA UNAVAILABLE (absent from discoveries)`, present-but-
  no-signal shows `WAIT / NO SETUP`; Section C labelled discoveries;
  Section F derives from Sections C–D only. Deprecated `watchlist=`
  kwarg alias retained.
- `config/profile.yaml`: `permanent_watchlist` removed (deprecated,
  fallback-read only); `universes:` block documenting the separation.
- `config/intraday.yaml`: shared cap replaced by separate
  `tracking.max_tracked_candidate_symbols: 25` +
  `monitoring_coverage.max_monitored_symbols: 25` (in addition), with
  the displacement rationale in comments; legacy keys documented as
  deprecated fallback.
- `README.md`: intro corrected (discovery independent market-wide,
  monitoring separate, no preference), new Governance section, structure
  updated. `docs/n8n-workflow.md`, `CHANGELOG.md` updated.
- `tests/test_watchlist_governance.py` (new): 10 regression tests.

Backward compatibility: old profile/intraday keys still load (test 08);
report positional callers unchanged; Sections A–H order/titles kept
(Section E retitled); schedules, risk parameters, universe overlay and
scanner set untouched. Sample pipeline in a scratch copy: ranking
identical to the historical draft (BSE 72.2, BANKBARODA 70.7, GROWW 68.5,
KALYANKJIL 67.7, MEESHO 66.0), Section E shows all five monitored
symbols, Section G now lists 15 candidate signals (all WAIT at 1.5R vs
the 2.0 gate; YESBANK excluded as non-tradable) instead of 4–5
watchlist-only rows. The historical draft report in `reports/` was not
overwritten.

### Scheduler prompts — required coordinator action (not in this commit)

The live prompts live outside the repo
(`~/workspace/goals/daily-pre-market-stock-intelligence-report/crons/…`)
and were **not edited** here (schedules must be preserved; prompt edits
go through the scheduler). Until updated, they still say "permanent
watchlist" and instruct permanent-5-first analysis/tracking, partially
undercutting this fix at the LLM layer — mitigated only by the prompts'
own instruction to read README/config first, which now state the
governance rule. Recommended exact replacements, applied via cron
update with schedule/delivery unchanged:

- 08:30 report prompt: replace "Permanent watchlist always included even
  if absent from scanners: GROWW, BSE, KALYANKJIL, BANKBARODA, MEESHO."
  with "Monitoring coverage (config/monitoring_coverage.yaml: GROWW,
  BSE, KALYANKJIL, BANKBARODA, MEESHO) is reported in Section E for
  monitoring only, with no preference in discovery, ranking, consensus,
  signals or sizing; absent from discoveries it shows NO SETUP / DATA
  UNAVAILABLE." Step 4: "Analyse top candidates from independent
  market-wide discovery (Sections C–D); report monitoring coverage
  separately in Section E." Report format E: "Monitoring coverage table
  (reporting only, no preference)".
- Intraday prompt: replace "Watchlist + tracked symbols: permanent
  GROWW… plus top consensus from today's pre-market report, capped at
  config max_tracked_symbols" with "Tracked symbols: top consensus
  candidates first (config tracking.max_tracked_candidate_symbols, rank
  order), plus monitoring-coverage symbols in addition under their own
  cap (config monitoring_coverage.max_monitored_symbols) — monitored
  symbols never displace candidates." Digest "watchlist events" →
  "monitoring-coverage events".

## Regression evidence

- `tests/test_watchlist_governance.py`: **10/10 PASS** — (1) ranking
  identical with/without monitoring + twin-symbol score equality,
  (2) aggregation unchanged + no invented symbols, (3) signals
  symbol-blind + candidate-based levels generation, (4) sizing
  unchanged, (5) monitoring not imported/referenced by
  ranking/filters/signals/risk/aggregate/backtest/ingest/instruments
  (source grep + fresh-interpreter import isolation), (6) absent
  monitored symbol → NO SETUP / DATA UNAVAILABLE, (7) top-20
  discoveries intact + separate tracking caps (25 candidates + 5
  monitored), (8) legacy config keys + report alias still load,
  (9) candidate/discovery universe independent of monitoring list,
  (10) no affirmative preference/priority language for monitored
  symbols in README/config (negations/deprecation notes excepted).
- `tests/test_smoke.py` (V1): **8/8 PASS**. `tests/test_phase3_analytics.py`:
  **8/8 PASS**.

## Audit of other user preferences hardcoded as logic

| Preference | Where | Verdict |
|---|---|---|
| Capital ₹1–3 lakh (default ₹2L) | `profile.yaml capital_inr`, read by `risk.sizing_table` | Legitimate config — user-stated, parameterised, symbol-blind. |
| Risk 0.75%/trade, 25% max position, max 5 positions | `profile.yaml risk:`; 0.75/25 read by sizing; max-5 not enforced in V1 code (prompt-level only) | Legitimate config. Note: max-5 unenforced in code is a completeness gap, not a governance/bias issue; V2 risk defaults remain a pending decision. |
| Min R:R 2.0 gate | `profile.yaml`, read by `signals.make_signal` | Legitimate config (1.5R-vs-2R conflict already tracked as pending user decision). |
| NIFTY 200 universe | `profile.yaml universe` + `filters.universe_file`, enforced as tradable overlay in `filters.py`/`ranking.py` | Legitimate stated universe constraint, applied uniformly to all symbols; broad discovery still surfaces outside names flagged, not dropped. Governance-clean provided it is understood as the tradable overlay, not discovery — now documented as such. |
| Schedules (08:30 report, 5-min monitor, 15-min digest) | Scheduler + `profile.report_time_ist` / `intraday.yaml` mirrors | Legitimate config; mirrors are documentation, scheduler is source of truth. Unchanged by this fix. |
| Intraday + swing styles, moderate risk, capital preservation, manual execution | Profile + prompts | Legitimate stated preferences; manual-execution is a hard safety rule, correctly absolute. |
| Filters (₹50 floor, 100k volume, 60 bars), ranking weights, scanner set/weights | `profile.yaml`, `scanners.yaml` | Legitimate methodology config, uniform across symbols, audited/documented. |
| Monitored five symbols | Was: profile/intraday/README/prompts + cli eligibility | Was a governance issue (this RCA); now legitimate monitoring-coverage config with no trading effect. |
| Sample/draft artefacts (hardcoded 21 Dec verdict, levels path) | `cli.cmd_sample` | Dated draft only, labelled draft; not live logic. Acceptable, but should not be mistaken for a general report path. |

## Remaining risks

1. **Scheduler prompts still carry the old language** until the
   coordinator applies the replacements above — the largest residual
   bias channel, because the live report is LLM-assembled.
2. **Research-depth asymmetry**: even with corrected prompts, whoever
   fills fundamentals/news scores must cover top candidates as deeply as
   monitored symbols, or coverage % differences will reintroduce soft
   bias through score inputs (missing = neutral 50, coverage printed).
3. **Levels-file coverage**: signals/snapshots still only exist for
   symbols the research step puts in the levels file. That is now
   candidate-anchored, but the file's construction must follow the
   ranked candidate list, not habit.
4. **Prediction log history** before this fix contains watchlist-only
   signals; performance stats over that window inherit eligibility bias
   and should be read with that caveat (history not rewritten).
5. Deprecated fallback keys remain readable by design; if an old config
   copy resurfaces it will silently re-supply the monitored list —
   reporting-only now, so impact is bounded to Section E coverage.

## Addendum 21 Dec 2026 — superseded by dynamic-universe governance
The monitoring-coverage model above was superseded the same day: no
hardcoded stock symbols anywhere in production logic/config/prompts/
reports, no permanent monitoring list. This RCA is retained unrewritten
as historical evidence. Current model: `docs/reports/hardcoded-symbol-audit.md`,
`docs/reports/dynamic-universe-governance-report.md`.
