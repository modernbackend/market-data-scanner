# Dynamic-Universe Governance — Delivery Report (21 Dec 2026)

Supersedes monitoring coverage. No hardcoded stock symbols anywhere in
production logic/config/scheduler prompts/report instructions; no
permanent/favourite/pinned list; candidates only from dynamic sources.
Nothing pushed/merged/deployed; remote branches fix/watchlist-governance
and feature/meta-muse-v2-phase3.1 remain empty at main ff6d50e pending
the user's approval of exact changes.

## Architecture / data flow
Instrument master (exchange files, metadata) → instrument universe.
Scanner consensus (20 Chartink scanners) + approved providers → discovery
universe → uniform eligibility/liquidity/data-quality gates → tradable
universe → objective ranking → candidate universe (only signal-eligible)
→ dynamic monitoring universe (top candidates rank-order limit + open
paper positions + authorised events, separate limits; new entrants added,
ineligible removed, no fallback). Reports data-driven, source+timestamp
per stock, NO QUALIFYING SETUP when none. Config holds limits/rules only.

## Audit summary
Full audit: docs/reports/hardcoded-symbol-audit.md. Production removals:
monitoring_coverage.yaml deleted, monitoring.py rewritten dynamic,
report Section E replaced, cli sample/report de-hardcoded, profile/
intraday/scanners config cleaned, ingest example syntheticised.
Historical reports/RCA retained as history with supersession addenda.
Test fixtures syntheticised except justified parser fixtures.

## Tests (all green, local)
test_dynamic_universe_governance 10/10 (the 10 specified tests),
test_smoke 8/8, test_instruments 10/10, test_phase2_data 11/11,
test_phase3_analytics 8/8, test_phase31_modules 15/15,
test_phase31_rs 9/9, test_phase31_ca_discontinuities 5/5. Total 76.

## Scheduler prompts
Before/after bodies + diffs: docs/reports/scheduler-prompts-before-dynamic-universe.md
(parent applies via cron.update; schedules/delivery/thresholds unchanged:
08:30 Mon–Fri report, 5-min intraday 09:20–15:30, digest_15_min).
One-off 09:32 recheck contains dated scanner-derived symbols/levels;
expires today, parent to leave or genericise.

## Preserved
V1 risk 0.75%/max 5, 2R gate, scanner methodology, schedules/delivery,
manual execution, broker deferred, Phase 3.1 shadow-only. Pending
decisions untouched (broker, 1.5R/2R, broad-market scope, Sections A–H
redesign, V2 risk defaults).

## Proposed GitHub changes (awaiting approval, NOT pushed)
- fix/watchlist-governance ← governance+dynamic manifest (see
  ~/workspace/github-staging/manifest-governance-dynamic.txt), PR to main.
- feature/meta-muse-v2-phase3.1 ← phase3.1 manifest (36 files), PR to main.
- Shared README/CHANGELOG staged branch-specifically; status-register/
  complete-report dynamic addenda ride the phase3.1 manifest.
- Scheduler prompt after-bodies applied via cron.update separately.

## Limitations / blockers
Prompt after-bodies not yet applied (parent action). One-off recheck
prompt decision pending. NSE/index/sector data still UNAVAILABLE (403,
not bypassed). Sample data is a dated snapshot, classified as such.
