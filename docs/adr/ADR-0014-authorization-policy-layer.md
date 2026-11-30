# ADR-0014: Authorization through an in-process policy layer

- **Status:** Accepted (Gate 4 proposal)

## Context

Requirements:

- Permissions × scopes × sensitive classes × separation-of-duties invariants (USER_ROLES_AND_PERMISSIONS).
- **List filtering** must happen in the database, never by filtering after loading (legacy TD-03).
- The same rules must apply to the API, AI tools, the MCP server, exports, search, analytics and webhooks.

## Decision

A single **policy module** in the backend:

| Function | Purpose |
| --- | --- |
| `can(actor, action, resource)` | Object checks |
| `scope_filter(actor, action, model)` | Returns a database filter expression applied to every list query |
| `visible_fields(actor, resource_type)` | Field-level masking for sensitive classes, used by the response schemas |
| `sod_check(actor, action, resource)` | The SOD-1…9 invariants. These are not configurable |

- **Policy data** (role templates, grants and scopes) is cached per membership (ADR-0008).
- **Every application-service command and query must call the policy module.** An architecture test fails CI if an endpoint or tool bypasses it.
- A **generated matrix test** covers role × capability × scope (USER_ROLES §8).
- **Defense in depth:** PostgreSQL row-level security for tenant isolation (ADR-0006). Row-level security is not used for intra-tenant roles, because that logic is too rich to keep in SQL policies.

## Alternatives considered

| Option | Assessment |
| --- | --- |
| OpenFGA (Zanzibar-style) | Excellent for relationship checks, but list filtering needs reverse lookups or syncing |
| Cedar or OPA | Good for checks; data filtering is still maturing |
| Django-guardian object permissions | A row-explosion risk |

## Revisit triggers

- Sharing models become graph-like (for example, ad-hoc sharing of arbitrary records across clients).
- An external policy audit requires a standard language.
