# Indian Stock Intelligence & Signal System

Research tooling for broad NSE/BSE equity discovery, market-data analysis,
conditional swing/intraday signals, risk sizing, reporting and backtesting.
It is **signals-only**: no broker connection, credentials, or order placement.
It does not claim profitability.

## Quick start

Run from the repository root (the package currently requires an editable
install because runtime data/config paths are repository-relative):

```bash
git clone https://github.com/modernbackend/market-data-scanner.git
cd market-data-scanner
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.lock
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check

stock-intel --help
stock-intel sample
python -m pytest -q
python scripts/audit_hardcoded_symbols.py
```

For legacy test files, run from the repository root:

```bash
for test_file in tests/test_*.py; do PYTHONPATH=src python "$test_file"; done
```

The sample command uses committed sample inputs. A normal report requires
fresh scanner exports and any required source-labelled market data; see
`docs/data-coverage-phase2.md`. Do not interpret missing inputs as an empty
scan or a no-setup result.

## Architecture

```mermaid
flowchart LR
  A[Chartink exports / approved sources] --> B[Ingestion + aggregation]
  C[NSE/BSE EOD and approved OHLCV] --> D[Indicators + data quality]
  B --> E[Eligibility + ranking]
  D --> E
  E --> F[Conditional signals]
  F --> G[Risk sizing]
  G --> H[Report + prediction log]
  H --> I[Human review / manual execution]
  E --> J[Research backtests]
```

Discovery is dynamic and market-wide. Uniform eligibility/data-quality
rules determine tradability; ranking determines candidates. No fixed ticker
list receives discovery, ranking, signal or sizing preference. Monitoring
coverage is separate from candidate eligibility.

## Project map

- `src/stock_intel/` — ingestion, analytics, ranking, signals, risk, CLI,
  reporting, storage and backtesting.
- `config/` — scanner, profile, data-quality, monitoring and scheduler
  configuration. Scheduler YAML is documentation; external orchestration
  must enforce it.
- `tests/` — offline regression and compatibility tests.
- `docs/implementation-status-register.md` — **single source of truth**
  for implementation/integration/verification status.
- `docs/adr/` — durable architecture and policy decisions.
- `docs/history/` — dated phase reports and historical evidence.
- `docs/reports/` — current audits and operational reports not yet
  superseded or archived.

## Safety and evidence

All candidates must come from current discovery inputs; missing or stale
data remains explicitly unavailable. Backtests are research evidence, not
profitability guarantees. Execution remains manual. Read the status
register before relying on a component, and consult the ADRs for decisions
that should not be reinterpreted from historical reports.
