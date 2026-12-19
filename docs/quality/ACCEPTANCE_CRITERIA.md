# Acceptance criteria

## 1. Definition of Done (applies to every feature)

A feature is **done** only when **all** of the following are true. A screen that exists is not done.

| # | Criterion | Evidence |
| --- | --- | --- |
| DoD-1 | **Backend:** commands and queries implemented through the module's application services. Domain invariants enforced, with database backstops where specified | Code review; architecture tests pass |
| DoD-2 | **Permissions:** policy declared (`can`, `scope_filter`, `visible_fields`, `sod_check`). The role × capability matrix tests pass. The generated isolation tests cover the new routes | ST-AUTHZ / ST-ISO green |
| DoD-3 | **Validation:** API schema, domain rules and DB constraints. Problem Details errors with stable codes, localized in EN and AR | Contract tests |
| DoD-4 | **Business rules:** every catalogue rule in scope has a test named with its ID, and it passes | Rule-ID coverage job = 100% |
| DoD-5 | **Frontend:** screens implement all five standard states, in EN and AR, light and dark, desktop and mobile. Accessibility checks pass. No raw HTML (lint) | Component tests, visual baselines, axe |
| DoD-6 | **Workflow:** the related user journey runs end-to-end in Playwright in both languages, with the success criterion from USER_JOURNEYS measurable | E2E green |
| DoD-7 | **Audit and events:** mutations write audit events. Domain events are in the outbox. Notifications are delivered | Audit coverage test |
| DoD-8 | **Performance:** list endpoints meet their query budgets. No unbounded queries. Route chunk within the bundle budget | CI checks |
| DoD-9 | **Security:** SAST, SCA and secrets scans clean. Threat model updated if a new surface was added | CI + review |
| DoD-10 | **Docs and operability:** API docs generated; feature flag and entitlement declared; metrics and logs without personal data; runbook updated if needed | Review checklist |
| DoD-11 | **Product sign-off:** the product owner verifies the acceptance criteria below on staging, in both languages | Signed in the release checklist |

## 2. Module acceptance criteria (measurable)

Rule IDs are in [business_rules.yaml](business_rules.yaml). FR, NFR and journey IDs are in the product and UX docs.

### Tenancy and IAM (R0)

1. A new tenant is usable without vendor intervention. Two tenants with mirrored data show **zero cross-tenant reads or writes** across all routes, jobs, files, cache, search, exports and AI tools (ST-ISO-01..06; R-1..R-3).
2. Every role signs in with e-mail and password, with no second factor (ADR-0058, 19 Dec 2026). Password reset and invitations work, with no user enumeration.
3. SOD-2, SOD-3, SOD-9 and N-23 hold, including through the API directly.
4. A restore drill of a staging cell meets RPO ≤ 15 min and RTO ≤ 4 h.

### People, HR-lite (R1; evaluations R3)

1. Leave requests follow A-7 and A-8. Ledger balances equal entitlement − usage for every person and year. Cancellation reverses correctly (N-13). Cross-year requests split per year (N-14).
2. Approved leave reduces capacity in the scheduler within 1 minute of approval, and never changes a performance metric (N-12).
3. Field masking: users without `COMP`, `PERS` or `HLTH` never receive those fields in any response or export (ST-AUTHZ-05).
4. R3: evaluations satisfy E-1..E-8 and SOD-4. 100% of published evaluations have an approver different from the writer (audit query).

### CRM and commercial (R1)

1. L-1..L-10 pass. The lead → proposal → agreement journey (J2) completes in EN and AR.
2. A 5-line proposal is built from the catalogue in ≤ 10 minutes in a usability test (J2 target). Totals match the server to the minor unit.
3. Change orders create new agreement versions. Approved versions are immutable (L-10). N-1 and N-2 hold for retainers.

### Delivery, resourcing and time (R1)

1. D-1..D-10, L-11 and L-12 pass. The kickoff journey (J3) takes ≤ 20 minutes with templates.
2. The scheduler shows confirmed and tentative load separately (N-11). Every drag action has a keyboard and single-pointer alternative.
3. Timesheets lock on approval (N-3). Submitting a week takes ≤ 3 minutes in a usability test (J5). Compliance is ≥ 90% at pilots by the first workday.

### Finance (R1; ZATCA R2)

1. L-13, L-14, SOD-5 and N-5..N-10 pass, including the concurrency tests: no numbering gaps, no over-allocation.
2. The invoice run for 30 agreements is reviewed and issued in ≤ 45 minutes (J9). Every invoice line traces to its source. Nothing is billed twice.
3. Egypt ETA: ≥ 98% first-pass acceptance in the provider sandbox on the test corpus. Rejections cannot be marked final (N-8).
4. Profitability shows "unavailable" with a reason when inputs are missing (L-15, N-17). Media spend is excluded from revenue (L-16).

### Client portal (R1)

1. SOD-8: the portal contract test passes, so no internal or class-tagged fields can appear. Client users see only their company's published items.
2. A client approval on mobile takes ≤ 1 minute in a usability test (J7). Decisions are bound to the version (N-4).
3. Comments default to internal (N-19).

### Client results and reports (R2)

1. Connected channels sync daily, with freshness shown. Stale data is labelled, never fabricated.
2. Client report numbers pass the numeric-consistency check (N-16). An AM publishes a report in ≤ 1 hour (J10).

### AI and automation (R1/R2)

1. SOD-6, E-8, N-15 and N-16 pass. The AI eval release gates pass: F1 factual accuracy ≥ 95%, and 100% on the safety subsets (AI_GOVERNANCE §3.3).
2. AI is disabled by default. The opt-in disclosure is shown. Caps stop calls with a clear message.
3. Automations are idempotent, and only notify or propose.

### Analytics and dashboards (R1)

1. Every KPI tile drills down to its records. Read models reconcile nightly with sources (zero unexplained drift).
2. The owner's weekly review (J11) takes ≤ 10 minutes in a usability test. Dashboards p95 < 1.5 s on the large-tenant dataset (PT-5).

### Integrations (R2)

1. Accounting sync of invoices, credit notes and payments happens exactly once (external-ID map), with an error rate < 0.5%.
2. Webhooks are signed and retried; endpoints pointing at private networks are rejected (ST-SSRF).

### Legacy migration (R1)

1. N-24: the validator passes all 25 checks on the agency's copy. The review queue is signed off. Post-load reconciliation matches the pre-load reconciliation exactly.
2. The cutover freezes the legacy app first. The source hash is recorded before and after the final extraction.

## 3. Non-functional acceptance (release level)

| Area | Criterion |
| --- | --- |
| Performance | PT-1..PT-6 targets met on staging at production size |
| Availability | SLOs instrumented. Alerting tested. Restore drill passed in the release quarter |
| Security | The R-level security acceptance from SECURITY_TEST_PLAN §4. No open high or critical findings |
| Accessibility | WCAG 2.2 AA automated checks clean. Manual keyboard and screen-reader pass on the critical journeys, in EN and AR |
| Localization | No missing translation keys. Arabic content reviewed by a native reviewer. RTL visual baselines approved |
