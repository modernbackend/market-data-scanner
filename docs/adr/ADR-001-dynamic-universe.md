# ADR-001: Dynamic market-wide discovery

- **Status:** Accepted
- **Decision date:** 21 Dec 2026
- **Scope:** Discovery, tradability, ranking, candidate and monitoring universes

## Decision

Discover candidates dynamically from current scanner results and approved
data sources. Apply the same eligibility, liquidity and data-quality gates
to every discovered instrument. NIFTY 200 membership is an overlay/metric,
not a discovery or tradability gate. Do not maintain hardcoded ticker lists
or permanent/favourite/pinned symbols in production logic, configuration,
scheduler prompts or reports.

Keep the concepts separate: instrument universe → discovery universe →
tradable universe → ranked candidate universe. Monitoring is generated
from current candidates, paper positions and authorised events; it cannot
add a symbol to discovery or grant signal/sizing preference.

## Rationale

A fixed monitoring list can silently constrain signal eligibility and
research attention. Dynamic discovery with uniform gates makes candidate
selection reproducible and avoids ticker-specific privilege.

## Consequences

Reports must disclose source, timestamp and data gaps. No discoveries or
missing scanner results must not be described as a successful empty scan.
Historical monitoring/watchlist reports remain evidence only and are
superseded by this decision.

## Evidence

See [dynamic-universe governance history](../history/dynamic-universe-governance-report.md)
and the [hardcoded-symbol audit](../reports/hardcoded-symbol-audit.md).
