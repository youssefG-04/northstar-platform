# ADR-0023: Connection pooling with row-level security

- **Status:** Accepted (1 Dec 2026, user decision after the S0.6 research)
- **Evidence:** [S0.6_RESEARCH.md §1](../delivery/slices/S0.6_RESEARCH.md)

## Context

Every cell runs many API, worker and scheduler processes. Without a pooler, PostgreSQL's connection count grows with them. A pooler reuses server connections across tenants, so any tenant context that outlives a transaction becomes a cross-tenant leak (threat T1).

## Decision

1. **PgBouncer 1.26 in transaction mode** in front of PostgreSQL in each cell, with:
   - `max_prepared_statements` > 0 (psycopg 3 uses protocol-level prepared statements; without this, 17 of 20 concurrent clients failed in the test);
   - SCRAM authentication.
2. **Django's built-in psycopg pool** in each process, with a `reset` hook (`RESET ALL`) that clears any session state when a connection is returned. `CONN_MAX_AGE = 0`, as required by the pool.
3. `DISABLE_SERVER_SIDE_CURSORS = True` when behind the transaction pooler.
4. **The tenant context stays transaction-local** (`set_config(..., true)`, rule R-2, enforced by lint). The stress test showed it is the property that makes transaction pooling safe: 0 leaks in 6,000 transactions, against a leak on every check for the session-level control.
5. **A CI job runs the isolation stress test through PgBouncer.**

## Alternatives considered

| Option | Why not |
| --- | --- |
| Amazon RDS Proxy | Managed, usage-priced, and cloud is deferred. Prepared statements pin sessions, which lowers multiplexing with psycopg |
| Django pool only | Does not bound total connections as processes scale |
| Pgpool-II, Odyssey, PgCat, Supavisor | Less proven for this pattern, or built for sharding and fleet scale we don't need |

## Consequences

- One more component per cell to operate and monitor (pool saturation, wait time).
- Session-level features (`LISTEN`/`NOTIFY`, session advisory locks, `SET`) are unavailable through the pooler. Jobs that need them use a direct, dedicated connection.
