# n8n-equivalent workflow (optional alternative orchestrator)

Primary orchestration is the Muse weekday 08:30 IST scheduled report.
If the user later wants n8n (or any scheduler), the workflow is:

1. **Schedule trigger** — Mon–Fri 08:30 Asia/Kolkata.
2. **Holiday check** — fetch NSE holiday calendar (published data); if
   holiday, send market-closed note + next-session context, stop.
3. **Scanner ingestion** — for each enabled scanner in
   `config/scanners.yaml`: use saved CSV exports (human/browser step) or
   the polite public fetch; on 403/429 mark that scanner failed and
   continue with the rest — never bypass.
4. **Execute Command** — `PYTHONPATH=src python3 -m stock_intel.cli report
   --date <today> --results data/results-<today>.csv --levels <levels.csv>`
   (aggregation, filters, ranking, signals, sizing, Sections A–H skeleton,
   prediction logging).
5. **AI research node** — market overview, fundamentals, dated news with
   source links; fills Sections A/D/F/H prose. No fabricated figures.
6. **Storage node** — append ranking/signals to SQLite/CSV (or Google
   Sheets/PostgreSQL if configured with the user's own credentials).
7. **Notify** — Telegram/email/chat delivery of the report.
8. **09:32 recheck branch** — second schedule: gap/trigger/VWAP validation
   for top candidate setups; monitoring is dynamic (candidates + open paper positions + authorised events), no fixed symbol list.
   (reporting only, separate cap — never displacing candidates);
   update, never rewrite history.
9. **Error branch** — any node failure sends a plain-language alert naming
   the failed source; partial report still delivered with gaps stated.

Credentials (broker API, Sheets, Telegram) belong in the orchestrator's
secure credential store / Muse secure vault — never in this repo.
