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

## Languages

All UI strings exist in English and Arabic. Layout uses logical CSS properties only (RTL).
