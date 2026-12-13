# Test strategy — Phase Ten

**Principle (from the brief):** a feature is complete only when its backend, frontend, validation, permissions, tests and business workflow all work. "The screen exists" is not completion. The Definition of Done is in [ACCEPTANCE_CRITERIA.md §1](ACCEPTANCE_CRITERIA.md).

**Companion documents:**

- [ACCEPTANCE_CRITERIA.md](ACCEPTANCE_CRITERIA.md)
- [QUALITY_GATES.md](QUALITY_GATES.md)
- [business_rules.yaml](business_rules.yaml) + [check_catalogue.py](check_catalogue.py)
- Security testing: [../security/SECURITY_TEST_PLAN.md](../security/SECURITY_TEST_PLAN.md)
- Migration testing: [../migration/](../migration/)

## 1. The rule catalogue is the backbone

[business_rules.yaml](business_rules.yaml) holds **89 business rules**, each with given/when/then, release, test level and legacy evidence:

| Group | Count | Status |
| --- | --- | --- |
| Legacy lead-to-cash, delivery and evaluation rules | 32 | Ported |
| Broadened rules | 13 | Generalized |
| New rules (SOD invariants, tenancy rules from the spikes, new platform rules) | 30 | New |
| Payroll and attendance | 14 | Retired, by the Gate 3 scope decision |

Releases: R0 9, R1 56, R2 2, R3 8.

[check_catalogue.py](check_catalogue.py) runs on 30 Nov 2026 and **passes**:

- Valid schema and unique IDs.
- **72 legacy-test citations all exist** in the legacy suite.
- **Every rule ID referenced anywhere in `docs/` (65 IDs) is defined.**

A negative test proved that it fails on a duplicate ID, a missing legacy test, a missing e2e test and a retired rule given a release.

**How it is used:**

1. Each active rule must have at least one automated test in the new repository, named after its ID (for example `test_L_13_issued_invoice_immutable`). A CI job maps test names to rule IDs and **fails if an active rule for the current release has no test** (QUALITY_GATES G-PR-6).
2. **42 of the 75 active rules have legacy test evidence.** Those legacy tests are the behavioural reference: when a rule is ported, its new test must assert the same outcome.
3. Retired rules stay in the catalogue, with their legacy tests cited. If payroll or attendance ever returns, the specification already exists.

## 2. Test levels

| Level | Purpose | Tooling | Environment | Owner | Runs |
| --- | --- | --- | --- | --- | --- |
| **Domain unit** | Invariants and calculations: rule IDs at the `domain` level; money, tax, FX, rollover, leave counting, weighted score | pytest (+ Hypothesis for money, tax and date properties) | In-process, no database | Module team | Every commit |
| **Application / integration** | Commands and queries against real PostgreSQL with row-level security; policy matrix; outbox; query budgets; most rule IDs (`application` level) | pytest-django, two-tenant fixtures, factory_boy | Ephemeral PostgreSQL (Testcontainers) | Module team | Every PR |
| **Isolation** | Cross-tenant suite generated over the router registry; RLS, composite-FK and pooling regressions (R-1…R-3) | Custom generator + pytest | Ephemeral PostgreSQL, application role | Platform team | Every PR |
| **API contract** | OpenAPI schema, Problem Details, pagination, ETag and idempotency; portal schema allowlist (SOD-8) | schemathesis + OpenAPI diff | Ephemeral stack | Platform team | Every PR |
| **Frontend unit and component** | Components (all five states), hooks, formatters and parsers (money, duration, digits) in EN and AR | Vitest + Testing Library + MSW (generated handlers) + axe | jsdom | Frontend team | Every PR |
| **End-to-end** | Critical journeys J1–J15 (USER_JOURNEYS ★) per role, in **Arabic and English** | Playwright | Preview environment (per PR) and staging (nightly) | QA + teams | PR (smoke) / nightly (full) |
| **Visual regression** | Page templates × {en, ar} × {light, dark} × {desktop, mobile}; PDF templates | Playwright screenshots; PDF rasterization | Preview / staging | Frontend team | PR on UI changes |
| **Accessibility** | WCAG 2.2 AA: axe plus keyboard-path scripts (drag alternatives, focus not obscured) | axe-core + Playwright | Preview | Frontend team | PR on UI changes |
| **Security** | SAST, SCA, secrets, IaC, DAST, AI red-team, pentest | See SECURITY_TEST_PLAN | CI / staging | Security | PR / weekly / pre-GA |
| **Database migration** | Expand/contract safety, dry run on a production-like schema, rollback rehearsal | Django migrations + lint + snapshot restore | Ephemeral + staging snapshot | Platform team | Every PR with migrations |
| **Legacy data migration** | Profile → transform → validate (25 checks) → load → post-load reconciliation | `docs/migration/tools` (+ R1 importer) | Isolated copies | Migration owner | Per agency dry run and cutover |
| **Performance and load** | NFR-PERF targets; month-end and Monday peaks; 1,000-tenant fairness | k6 + synthetic data generator | Staging (production-sized) | Platform/SRE | Before R1, before each cell, quarterly |
| **Resilience** | Provider outages, AZ failover, outbox lag, DLQ handling | Fault injection in staging; game days | Staging | SRE | Quarterly (RELIABILITY §6) |
| **AI evaluation** | Feature eval sets and thresholds (AI_GOVERNANCE §3) | Eval harness, programmatic + rubric grading | Eval account | AI team | On prompt, tool or model change, and nightly |

**Proportions (target):** about 60% domain and application tests, 20% isolation and contract (generated), 15% component, and 5% end-to-end. E2E covers journeys, not every rule.

## 3. Test data

| Need | Approach |
| --- | --- |
| Unit and integration | Factories per aggregate (factory_boy), with realistic Arabic and English names and mixed-direction content. **A two-tenant fixture with mirrored data is the default for every integration test** |
| Clock and timezone | Injected clock (BACKEND §9). Tests pin dates and the company timezone. **No test depends on "today"**; the legacy suite had a date-fragile leave test (TD-21) |
| E2E | Each spec **creates its own prerequisites through the API** (seeding endpoints in non-production only). No ordering dependencies; the two pre-existing legacy e2e failures depended on earlier specs |
| Demo / sandbox tenant | Built from the legacy demo company **through the migration toolkit** (Phase Nine output), so demo data exercises the importer too |
| Performance | Synthetic generator scaling the demo agency profile: up to 150 staff, 3 years of time entries, 60 clients, 1,000 tenants |
| AI evals | Synthetic or consented, redacted datasets (AI_GOVERNANCE §3.1) |
| Production data | **Never** used in lower environments |

## 4. Coverage and effectiveness targets

| Metric | Target | Enforced |
| --- | --- | --- |
| Active rules for the release with at least one test (rule-ID mapping) | **100%** | PR gate |
| Line coverage: domain and application layers | ≥ 85% | PR gate (no decrease of more than 0.5 percentage points) |
| Line coverage: backend overall | ≥ 75% | Report |
| `packages/ui` component coverage | ≥ 80% | PR gate |
| Mutation score: domain modules (mutmut, nightly) | ≥ 70% (finance and leave ≥ 80%) | Nightly report; tracked trend |
| Generated isolation tests: routes covered | 100% of routes × methods | PR gate |
| Critical journeys automated (★ J1, J2, J5, J6, J7, J9, J11) | 100%, in EN and AR | Release gate |

Coverage is a floor, not a goal. Rule-ID coverage and mutation score are the meaningful signals.

## 5. Performance test scenarios (targets from NFR-PERF)

| ID | Scenario | Load | Pass criteria |
| --- | --- | --- | --- |
| PT-1 | Interactive mix (lists, records, dashboards, writes) for the largest tenant | 200 concurrent users, 30 min | Reads p95 < 300 ms; writes p95 < 600 ms; dashboards p95 < 1.5 s; error rate < 0.1% |
| PT-2 | Month-end invoice run | 200 agreements per tenant, 20 tenants simultaneously | Each run < 60 s; e-invoice queue drains within SLA; no gaps in numbering (N-5) |
| PT-3 | Monday timesheet peak | 90% of users submit within 2 h across 300 tenants | p95 < 600 ms; no lock contention errors |
| PT-4 | Fairness | 1,000 tenants; one tenant floods exports and AI | Other tenants' p95 degrades < 10%; caps engage |
| PT-5 | Large-tenant analytics | 150 staff, 3 years of data | Dashboard p95 < 1.5 s from read models; nightly reconciliation < 15 min |
| PT-6 | Tenant export | 100-user tenant | < 15 min (NFR-PERF-04) |
| PT-7 | Soak | PT-1 at 50% for 8 h | No memory growth trend; stable p95 |

Each run publishes its results against the previous baseline. A regression of more than 10% on any p95 blocks the release (QUALITY_GATES G-REL-4). The scenarios are in `tools/perf`, and the results and how to run them in [PERFORMANCE_BASELINE](PERFORMANCE_BASELINE.md) (ADR-0054).

## 6. Regression strategy

- **New platform:** the full automated suite runs on every merge to main. The catalogue guarantees that business-rule regressions surface as named test failures.
- **Bugs:** every production defect gets a failing test first, named with its rule ID if it violated one. Otherwise a new rule is added to the catalogue.
- **Legacy (frozen) app:** baseline recorded 30 Nov 2026: **164 unit tests ran, 162 passed, 2 skipped** (environment-dependent). The last browser run (24 Nov) had 40 passed and 2 failed; both failures are pre-existing ordering issues. Security fixes to the legacy app, if approved, must keep this baseline.

## 7. Flaky tests and test hygiene

- A flaky test is quarantined within 24 hours (still run, not blocking). It is fixed or deleted within 5 business days. Quarantined tests may not exceed 1% of the suite.
- No sleeps: tests wait on conditions. Network calls to third parties are recorded or replayed (VCR), with nightly live-sandbox runs.
- Tests are independent and parallel-safe, each with its own tenant.

## 8. Ownership

- Each bounded-context team owns the domain, application and component tests for its module, and its catalogue rules.
- The platform team owns isolation, contract, migration and performance tooling.
- QA owns the E2E journeys and exploratory testing (bilingual testers for Arabic) per release.
- Security owns the security suites.
