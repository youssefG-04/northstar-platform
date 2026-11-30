# ADR-0005: PostgreSQL as the system of record

- **Status:** Accepted (Gate 4 proposal)

## Decision

A **managed PostgreSQL** service, on the latest major version the managed service supports, is the single system of record per cell. We use it for:

- **Isolation and integrity:** row-level security as tenant isolation in depth (ADR-0006), and transactional DDL migrations (fixes TD-18).
- **Domain modelling:** `numeric`/`bigint` for money; `timestamptz` for time; `jsonb` only for genuinely flexible attributes, never for core relations (fixes TD-14 and the JSON-in-text problem in the Gate 1 database analysis §3); check, exclusion and foreign-key constraints with tenant-composite keys.
- **Search:** full-text search with `arabic` and `english` configurations, plus `pg_trgm` (ADR-0016).

Operations:

- Point-in-time recovery with at least 7 days of retention, so the RPO is ≤ 15 minutes (NFR-REL-01).
- Encrypted storage with a KMS customer-managed key.
- Connections go through PgBouncer or the managed proxy, in transaction mode. This is compatible with per-transaction `SET LOCAL` tenant context.

## Alternatives considered

| Option | Why not |
| --- | --- |
| MySQL | No row-level security |
| SQL Server | Licence cost |
| MongoDB | Relational financial invariants |
| SQLite | Single writer (legacy TD-10) |

## Consequences

Strong integrity guarantees. Some analytics may later need a column store (ADR-0017).
