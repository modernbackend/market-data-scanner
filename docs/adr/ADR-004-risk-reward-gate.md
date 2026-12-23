# ADR-004: Separate T1 and T2 risk/reward thresholds

- **Status:** Accepted
- **Decision date:** 21 Dec 2026
- **Supersedes:** Any historical wording that describes a 1.5R-versus-2R
  conflict as unresolved

## Decision

The thresholds apply to different targets and are not contradictory:

- **Target 1:** minimum reward of **1.5R**.
- **Target 2:** minimum reward of **2.0R**.

A setup passes the configured gate only when both target thresholds are
satisfied. The thresholds are represented separately in configuration
(`risk.target1_min_r` and `risk.target2_min_r`). A setup that fails the
gate is WAIT unless an explicitly validated strategy-specific exception
is supplied and recorded.

## Rationale

The first target supports partial profit-taking; the second defines the
minimum reward for the remaining position. Treating the two thresholds as
one unresolved conflict incorrectly collapses two separate conditions.

## Consequences

Historical reports mentioning a pending 1.5R/2R decision are superseded.
Do not tune these values based on the held-out test set or claim
profitability from passing the gate.

## Evidence

See [signal implementation status](../implementation-status-register.md)
and the dated [Phase C evidence](../history/phaseC-adjusted-backtest-report.md).
