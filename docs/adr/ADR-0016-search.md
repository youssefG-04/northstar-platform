# ADR-0016: Search with PostgreSQL full-text search first

- **Status:** Accepted (Gate 4 proposal)

## Decision

Global and entity search use PostgreSQL:

- `tsvector` columns with `arabic` and `english` configurations;
- `pg_trgm` for fuzzy matching of names;
- Arabic normalization (alef forms, taa marbuta, diacritics) done in a generated column.

The search is always constrained by the policy `scope_filter` (ADR-0014). Results are paginated.

## Alternatives considered

OpenSearch and Meilisearch were deferred. They would add another surface to keep tenant-isolated and in sync.

## Revisit triggers

- Search p95 above 500 ms at real volumes.
- A need for semantic search over documents. Prefer `pgvector` in PostgreSQL first.
