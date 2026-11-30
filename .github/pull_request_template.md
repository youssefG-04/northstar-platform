## What and why

<!-- Slice / requirement IDs (e.g. S0.3, FR-IAM-03) and business-rule IDs (e.g. L-13, SOD-1) -->

## Definition of Done (docs/quality/ACCEPTANCE_CRITERIA.md §1)

- [ ] DoD-1 Backend through application services; invariants enforced (+ DB backstops where specified)
- [ ] DoD-2 Permissions declared; matrix + isolation tests cover new routes
- [ ] DoD-3 Validation with stable, localised (EN/AR) error codes
- [ ] DoD-4 Every in-scope rule has a test named after its ID; added to `docs/quality/rule_coverage.yaml`
- [ ] DoD-5 Frontend: five states, EN/AR, light/dark, desktop/mobile, accessibility checks
- [ ] DoD-6 Journey runs end-to-end (EN + AR) where applicable
- [ ] DoD-7 Audit events / outbox events written
- [ ] DoD-8 Query budgets and bundle budgets respected
- [ ] DoD-9 Security scans clean; threat model updated if a new surface was added
- [ ] DoD-10 Docs / ADR / runbook updated
