# Dynamic-Universe Governance — Final Acceptance Report (21 Dec 2026)

Base: remote `main` ff6d50e. Local stack: 3ff0516 (watchlist governance,
superseded in part) → cc9d372 (Phase 3.1, shadow/research) → fffd7c8
(dynamic universe) → acceptance-checks commit (this report; hash in
delivery message). Nothing pushed/merged/deployed. V1 risk 0.75%/max 5,
2R gate, broker deferred, scanner methodology, schedules/delivery
unchanged. Phase 3.1 remains shadow/research only.

## Check 3 — Test fixtures
RELIANCE/NIFTYBEES replaced everywhere in tests with synthetic
format-valid data: DUALCO/DUALCOIND, ISIN INE000A01018, BSE code 599001;
SYNTHETF, INF999A01010. No real instrument identifier was technically
necessary (ISIN check is format-only; ETF class keys off INF prefix/name),
so none retained. Fixtures labelled synthetic; never production defaults.

## Check 4 — NIFTY 200 data governance
- Approved source: https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv
- Last successful refresh: 2026-12-20T22:27:57Z via
  `scripts/refresh_nifty200.py`; 200 constituents; SHA-256
  011c458707f63f6c1ec807f96b6168dd67f6c20fa857b3191e56e5260de521d3
  (identical to prior unverified file — content was accurate).
- Mechanism: script is sole writer; atomic replace; count sanity band
  190–210; `--from-file` manual import of official CSV.
- Failure/stale: fetch/parse failure leaves file untouched, records
  MANUAL_REQUIRED in `data/universe/nifty200.meta.json`, exits non-zero;
  no 403/429 evasion. Loader (`config.load_universe`) warns per
  `filters.universe_stale_policy=warn`, `universe_max_age_days=45`
  (fail policy available); never silently substitutes another list.
- Manual additions: none permitted.

## Check 5 — Final hardcoded-symbol audit (machine-verifiable)
`scripts/audit_hardcoded_symbols.py` → exit 0 PASS, 0 production/scheduler
equity-ticker findings; evidence
`docs/reports/hardcoded-symbol-audit-evidence.json` (reference set: 200
constituents + formerly hardcoded symbols; scans src/, config/, scripts/,
tests/, docs/, reports/, 4 scheduler prompt files).
Counts: production exchange_identifier 88, index_identifier 30,
audit_denylist 43 (audit's own search terms); scheduler exchange 6,
index 14, equity 0; tests synthetic_fixture 115, exchange 61, index 12,
audit_denylist 5; historical_document 595 (retained evidence, not config).
BSE appears only as exchange identifier; index names only as benchmarks.

## Check 6 — Regression tests
All 8 suites, 76/76 PASS, log `docs/reports/dynamic-universe-test-log.txt`:
dynamic governance 10/10, instruments 10/10, smoke 8/8, phase2 11/11,
phase3 8/8, phase3.1 modules 15/15 + RS 9/9 + CA 5/5. Six properties
covered by governance tests 03–08 + 10 (new discoveries enter; removed
not reintroduced; no fallback; no symbol preference; source-backed
reports only; identical data → identical treatment).

## Check 7 — Git / staging (separate, unpushed)
- Governance+dynamic branch `fix/watchlist-governance` (empty at ff6d50e):
  manifest `manifest-governance-dynamic.txt` in staging (see delivery
  message for exact count/list).
- Phase 3.1 branch `feature/meta-muse-v2-phase3.1` (empty at ff6d50e):
  36-file manifest, unchanged, separate.
- Secret/name scan clean; staging-tree tests pass (delivery message).

## Outstanding exceptions
1. Historical docs/reports (595 token hits) retain former symbols as
   evidence; not production configuration, deliberately unrewritten.
2. Audit script + governance test contain former symbols as denylist
   search terms only.
3. Universe file is index-constituent data (governed above), not logic;
   eligibility overlay applies uniformly, no per-symbol preference.
4. Scheduler prompts applied/read back by coordinator (checks 1–2);
   audit scanned the 4 prompt copies: 0 equity tickers.
5. Push/PR/merge still require explicit approval.
