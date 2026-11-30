# ADR-0011: CI/CD and quality gates

- **Status:** Accepted (Gate 4 proposal)

## Decision

- **Workflow:** GitHub with trunk-based development. Branches are short-lived, and every change goes through a pull request with review.
- **Required checks on every pull request** (GitHub Actions):
  1. Formatting and linting: ruff, eslint, prettier, plus the logical-CSS-property rule.
  2. Type checks: mypy/pyright and `tsc`.
  3. Unit and domain tests. Every business rule ID needs at least one test (NFR-MAINT-01).
  4. **Architecture tests:** module boundary imports (ADR-0002) and no unscoped tenant queries (ADR-0006).
  5. API contract: the OpenAPI diff, and a check that the generated client is up to date.
  6. Migration safety: no destructive change without the expand/contract pattern, and a migration dry-run against a production-like snapshot schema.
  7. **Security:** dependency audit (pip-audit or OSV, npm audit), secret scanning, static analysis (Semgrep), and a container image scan.
  8. Integration tests against real PostgreSQL, including row-level security and cross-tenant suites.
  9. End-to-end smoke tests (Playwright, Arabic and English) on preview environments for UI changes.
  10. N+1 query budget assertions on list endpoints (NFR-PERF-03).
- **Release:**
  - The main branch deploys automatically to staging.
  - Production promotion is per cell, with an approval.
  - Migrations follow expand → deploy → contract.
  - Feature flags per tenant and plan.
  - Database migrations run as a separate job with the owner role.
- **Supply chain:** pinned lockfiles; Renovate or Dependabot for updates; signed images; an SBOM for every build.

## Consequences

The pipeline gives fast feedback and makes regressions in isolation, boundaries or contracts block merges. CI cost is managed with test sharding.
