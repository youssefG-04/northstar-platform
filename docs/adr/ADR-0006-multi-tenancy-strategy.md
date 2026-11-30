# ADR-0006: Multi-tenancy strategy

- **Status:** Accepted (Gate 4 proposal; detailed in MULTI_TENANCY_DESIGN, Phase Five)

## Context

NFR-SEC-01 requires tenant isolation that is enforced in the data layer, not just an `organization_id` filter that a developer can forget. Data-residency law in Egypt and Saudi Arabia may require country-specific hosting (see TECHNOLOGY_STACK_EVALUATION §5). We expect thousands of small and medium tenants.

## Decision

**Shared database and shared schema within a *cell*, plus defense in depth. Multiple cells for residency and enterprise isolation.**

1. Every tenant-owned table has a non-null `organization_id`.
2. Foreign keys are **composite**, `(organization_id, id)`, so a row can only reference rows of the same tenant.
3. **Application layer:**
   - The request resolves the tenant from the membership, never from client input alone.
   - Tenant-scoped base managers and repositories add the tenant filter.
   - Unscoped queries are blocked in code review and by a lint check.
4. **Database layer:**
   - PostgreSQL **row-level security** policies on every tenant table, keyed to `current_setting('app.organization_id')`, which is set with `SET LOCAL` per transaction.
   - The application connects as a role **without** `BYPASSRLS` and is not the owner of the tables.
   - Migrations run as a separate owner role.
5. **Files:** object keys are prefixed `org/<organization_id>/…`. Access goes through the API only, via short-lived signed URLs after policy checks.
6. **Every other surface** carries and enforces the tenant context:
   - caches (keys prefixed with the tenant);
   - search;
   - jobs (job payloads include the tenant, and the worker sets the context);
   - AI tool calls;
   - analytics read models;
   - exports.
7. **Cells:**
   - A cell is a full deployment (app, database, storage) in one jurisdiction, for example MENA-UAE, KSA, EU, or EG if required.
   - A global **directory service** maps a tenant to its cell. It holds tenant ID, cell, plan and status; it holds no business data.
   - A tenant lives in exactly one cell.
   - Moving a tenant is an export and import job.
   - Enterprise tenants may get a **dedicated cell or a dedicated database** with the same code.
8. **Tests:** cross-tenant isolation tests run on every endpoint, job, export, search query, AI tool and analytics query (NFR-SEC-01). Row-level-security tests run with the application role.

## Alternatives considered

| Option | Why not the default |
| --- | --- |
| Schema per tenant | Migration fan-out across thousands of schemas, connection and catalog bloat, and harder analytics |
| Database per tenant | Cost and operational load for small tenants. Kept for enterprise or residency |
| Application filter only (as the legacy) | One missed filter leaks data; there is no defense in depth |

## Consequences

- Strong isolation with low operating cost, and residency handled by cells instead of by code paths.
- The `SET LOCAL` discipline is required, which rules out session-level state with transaction pooling.
- Analytics across all tenants (vendor metrics) use separate, aggregated, opt-in pipelines.
