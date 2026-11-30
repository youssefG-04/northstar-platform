# Contributing

## Workflow

- Trunk-based: short-lived branches off `main`, one pull request per vertical slice or part of a slice, and the PR template's Definition of Done checklist.
- Every business behaviour traces to a rule ID in `docs/quality/business_rules.yaml`. Name tests after the rule: `test_L_13_issued_invoice_immutable` (Python) or `it('L-13: …')` (TypeScript). Add the rule to `docs/quality/rule_coverage.yaml` when its slice merges. From then on, CI requires that test.
- Architectural changes need a new ADR in `docs/adr/`. Accepted ADRs are superseded, never edited.
- Run `make ci` before pushing.

## Non-negotiables

These are enforced by CI. They cannot be waived (QUALITY_GATES §5).

- Tenant isolation:
  - tenant context only with transaction-local `set_config`;
  - composite tenant foreign keys;
  - no raw SQL built with string formatting.
- Rule-ID coverage for enforced rules.
- No secrets in the repository. No `DEBUG` in deployable settings. No raw HTML outside the sanitizer component.

## Adding a tenant-owned table

1. Subclass `kernel.models.TenantModel`. If you define `Meta`, write `class Meta(TenantModel.Meta)` and keep `*TenantModel.Meta.constraints`.
2. Point at other tenant tables with `kernel.fields.TenantForeignKey`.
3. In the migration, add `enable_tenant_rls("<table>")`, and `composite_fk(...)` for each `TenantForeignKey` (`kernel.migration_ops`).
4. Do tenant work inside `tenant_context(org)`. Requests get it from the middleware; jobs get it from `@tenant_job`.
5. Give every new route an entry in `ROUTES` in `backend/tests/routes.py`. CI fails for routes without one.

The architecture tests fail if steps 1–3 are missed.

## Adding an API operation

1. Decorate the handler, below the router decorator, with exactly one policy decorator from `contexts.iam.policy`:
   - `permission("<capability>:<action>")`, adding `step_up=True` for privileged commands;
   - `member()`;
   - `identity()`;
   - `public()`.

   CI fails for an operation without one.
2. Filter lists and lookups with `scope_filter(actor, permission, Model)`. Never filter after loading.
3. Raise `kernel.problems.Problem("<code>")` for errors, using a stable code with English and Arabic titles.
4. Add the route to `backend/tests/routes.py`. The isolation suite and the role-matrix suite are then generated for every role.

## Languages

All UI strings exist in English and Arabic. Layout uses logical CSS properties only (RTL).
