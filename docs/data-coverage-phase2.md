# Historical data coverage — Phase 2 (verified only, 21 Dec 2026)

Only actually ingested files count. No invented start dates.

| Dataset | Exchange | Available from | Latest | Quality / status |
|---|---|---|---|---|
| Equity EOD OHLCV (UDiFF bhavcopy) | BSE | 2026-12-18 | 2026-12-18 | VERIFIED — official file, 5,126 bars / 5,126 instruments, 0 quarantined, sha256 `2476d9ee…c377`, raw retained `data/raw/bse/2026-12-18/` |
| Equity EOD OHLCV (bhavcopy) | NSE | — | — | UNAVAILABLE / MANUAL_REQUIRED — official file fetch HTTP 403 on 20 Dec 2026 (single polite request, provider stopped, BLOCKED run logged). Parser implemented + fixture-tested (UDiFF + legacy). Manual path: download bhavcopy CSV/ZIP from nseindia.com, run `eod-ingest --exchange NSE --file …` |
| Instrument master | NSE | 2026-12-20 snapshot | 2026-12-20 | VERIFIED — Phase 1, 2,658 instruments |
| Instrument master | BSE | — | — | MANUAL_REQUIRED for security list; BSE bhavcopy above carries code+ISIN+symbol for 5,126 rows (2,473 ISINs match NSE master = dual-listed evidence; 2,653 BSE-only/other-series) |
| Index / sector-index EOD | NSE/BSE | — | — | UNAVAILABLE — not ingested in Phase 2; recommended: official index bhavcopy/manual CSV via same `eod-ingest` generic path, or broker history after selection |
| Corporate actions | NSE/BSE | — | — | Parser + storage implemented, fixture-tested; no real file ingested yet. Recommended: official exchange corporate-action file (manual download) |
| Delivery qty/% | NSE/BSE | — | — | Not in UDiFF equity bhavcopy ingested; legacy NSE delivery columns parsed when present. Recommended: NSE delivery (MTO) file manual ingestion; treat secondary reproductions as SECONDARY |
| Intraday candles / live quotes | NSE/BSE | — | — | BLOCKED — broker deferred; no feed connected |

**Gaps & next sources:** (1) NSE EOD history — manual bhavcopy files
per day (idempotent ingest, raw retained) or broker daily history
after selection (Upstox daily from 2000 at audit). (2) Multi-day BSE
history — same official UDiFF file per trading day; backfill politely,
one request/day-file, stop on block. (3) Index/sector history —
official index files. (4) Adjusted prices — corporate-action file
first; bars stay `UNADJUSTED` until adjustment is explicit and tested.
Parquet not adopted: SQLite at 5,126 bars/day is ample; revisit at
multi-year intraday scale.
