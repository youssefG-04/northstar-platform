# ADR-0017: Analytics through read models in PostgreSQL

- **Status:** Accepted (Gate 4 proposal)

## Decision

Dashboards and profitability use **precomputed read models**, maintained by event consumers (ADR-0007) and periodic reconciliation jobs. Examples:

- daily time cost by project and role;
- retainer burn per period;
- invoice and payment balances;
- metric observations by client and day.

- Every read model is tenant-scoped and protected by row-level security. Queries pass through the policy layer.
- Every figure records its source (it can drill down to its records), so the product never shows a number it cannot explain (FR-ANA-05; legacy L-15).
- A nightly **reconciliation** job compares read models to source totals and alerts on drift.

## Alternatives considered

ClickHouse, BigQuery and Snowflake are deferred until measurement shows that dashboards miss NFR-PERF-01 targets. They would add another isolation and residency surface.

## Consequences

Dashboards are fast (this fixes the legacy's 18,612-query dashboard). The cost is the work of maintaining event-driven projections.
