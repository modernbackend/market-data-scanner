# ADR-003: Signals only; no order placement

- **Status:** Accepted / non-negotiable
- **Decision date:** 20 Dec 2026

## Decision

The repository may discover instruments, evaluate data, generate conditional
signals, size hypothetical risk and record paper/research outcomes. It must
not place orders, connect to a broker for execution, store broker
credentials, or expose order-placement endpoints.

All trade execution remains a separate manual user action. Data-provider
interfaces, where later approved, are read-only and must not add execution
capability.

## Rationale

Keep the system within research and decision support. Avoid coupling
market-data access to account permissions or irreversible financial actions.

## Consequences

Tests use offline/synthetic fixtures. Provider failures and missing data
must be explicit. No strategy or report may imply an order was submitted.

## Evidence

See [broker selection deferred](ADR-002-broker-selection-deferred.md)
and [implementation status](../implementation-status-register.md).
