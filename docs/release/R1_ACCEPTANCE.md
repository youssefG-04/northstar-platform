# R1 acceptance pack

For the product owner's sign-off of R1 (ACCEPTANCE_CRITERIA DoD-11; QUALITY_GATES G-REL-6). It lists every R1 criterion of [ACCEPTANCE_CRITERIA](../quality/ACCEPTANCE_CRITERIA.md) §2 and §3 and every release gate, with its state and its evidence. Written in S1.13 part 5c on 14 Dec 2026, against main after part 5b.

Since 8 Dec 2026 Northstar runs only on this Mac (ADR-0043). "Staging" in the criteria means the local stack until hosting is approved. What needs hosting, people or a provider is said so, not counted as met.

**States**

| State | Meaning |
| --- | --- |
| **Met** | A test proves it and runs in every gate (`make gate`) |
| **Met locally** | Proven on the local stack; the criterion asks for staging or production size |
| **Partial** | The named part is met; the rest is said |
| **Usability test** | A timed target with real people (USER_JOURNEYS); nothing in the product is missing for it |
| **Pilots** | Measurable only with pilot agencies |
| **Provider** | Needs a contracted e-invoicing provider (X2) |
| **Model run** | Needs an AI evaluation with a model: memory for the local model, or a Claude key and approval of the cost |
| **Hosting** | Needs a hosted environment (ADR-0043) |
| R2, R3 | Not in R1 |

Every rule in scope has a test named after it, and the gate fails if one goes missing (`docs/quality/check_rule_coverage.py`): 65 rules, all of R0 and R1. Rule IDs are in [business_rules.yaml](../quality/business_rules.yaml); journeys in [USER_JOURNEYS](../ux/USER_JOURNEYS.md).

## 1. Module criteria (§2)

### Tenancy and IAM (R0)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | A new tenant is usable without vendor help; zero cross-tenant reads or writes everywhere | **Met** | Sign-up and the setup wizard (`auth.spec.ts`, `onboarding.spec.ts`); every route × method × role with the other tenant's ids (`test_isolation_generated.py`), jobs, files, cache keys, export and AI tools (R1_SECURITY_ACCEPTANCE ISO-01..06); R-1..R-5 |
| 2 | Sign-in with e-mail and password only (ADR-0058, 19 Dec 2026); reset and invitations without user enumeration | **Met** | `test_authn.py`, `test_rules_iam.py`; J1 with e-mail and password in `auth.spec.ts` and `keyboard.spec.ts`. No second factor: an accepted risk (THREAT_MODEL TM-09) |
| 3 | SOD-2, SOD-3, SOD-9 and N-23 hold, through the API too | **Met** | `test_rules_iam.py`, `test_policy_matrix.py` |
| 4 | Restore drill: RPO ≤ 15 min, RTO ≤ 4 h | **Met locally** | 14 Dec 2026 on the perf dataset: recovered in 12.8 s ([RESTORE_DRILLS](../quality/RESTORE_DRILLS.md)). RPO needs continuous archiving on a hosted cell: **Hosting** |

### People, HR-lite (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | Leave follows A-7, A-8; balances = entitlement − usage; N-13, N-14 | **Met** | `test_leave*.py`; `leave.spec.ts` (the request and HR's approval in the inbox) |
| 2 | Approved leave reduces capacity within a minute, never a performance metric (N-12) | **Met** | `test_N_12_approved_leave_reduces_capacity_and_nothing_else`: the capacity read straight after the approval has the leave |
| 3 | Without COMP, PERS or HLTH those fields never appear, exports included | **Met** | `test_ST_AUTHZ_05_personal_fields_are_omitted_without_PERS_in_details_and_lists`, R1_SECURITY_ACCEPTANCE AUTHZ-05; `people.spec.ts` |
| 4 | Evaluations (E-1..E-8, SOD-4) | R3 | E-8's AI half is R1 and met (AI below) |

### CRM and commercial (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | L-1..L-10 pass; J2 completes in EN and AR | **Met** | Rules: `test_crm*.py`, `test_commercial*.py`. J2 runs from start to finish in English and in Arabic (`pipeline.spec.ts`, `commercial.spec.ts`; part 5d-1) |
| 2 | A 5-line proposal from the catalogue in ≤ 10 min; totals match the server to the minor unit | **Usability test**; totals **Met** | Totals: the builder shows the server's totals (`commercial.spec.ts`, `test_commercial*.py`) |
| 3 | Change orders make new versions; approved versions immutable (L-10); N-1, N-2 for retainers | **Met** | `test_commercial*.py`, `test_billing.py`; J8's change order from start to finish in English and in Arabic (`change-orders.spec.ts`; part 5d-2) |

### Delivery, resourcing and time (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | D-1..D-10, L-11, L-12 pass; J3 in ≤ 20 min with templates | Rules **Met**; time **Usability test** | `test_delivery*.py`; `delivery.spec.ts` (a project from the template, closing refused with open work, a deliverable submitted) |
| 2 | Confirmed and tentative load apart (N-11); every drag has a keyboard and single-pointer way | **Met** | `test_schedule.py`; `schedule.spec.ts` (booking and splitting without dragging), `delivery.spec.ts` (the timeline with the keyboard), `pipeline.spec.ts` (a stage moved with the keyboard) |
| 3 | Timesheets lock on approval (N-3); a week submitted in ≤ 3 min (J5); ≥ 90% compliance at pilots | N-3 **Met**; J5 **Usability test**; compliance **Pilots** | `test_time.py`; `time.spec.ts`, `keyboard.spec.ts` (J5's week, EN and AR) |

### Finance (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | L-13, L-14, SOD-5, N-5..N-10, with concurrency: no numbering gaps, no over-allocation | **Met** | `test_billing.py`, `test_payments.py`, `test_expenses.py`, `test_einvoices.py` |
| 2 | 30 agreements' invoice run reviewed and issued in ≤ 45 min (J9); every line traced; nothing billed twice | Tracing and billing once **Met**; time **Usability test** | `billing.spec.ts`; PT-2 ran 20 studios' month-end runs ([PERFORMANCE_BASELINE](../quality/PERFORMANCE_BASELINE.md)) |
| 3 | Egypt ETA: ≥ 98% first-pass acceptance in the provider's sandbox; rejections never final (N-8) | N-8 **Met**; 98% **Provider** | `test_einvoices.py`. Until a provider is contracted, invoices are submitted by hand (S1.8) |
| 4 | Profitability "unavailable" with a reason (L-15, N-17); media spend not revenue (L-16) | **Met** | `test_analytics.py`; `insights.spec.ts`, `home.spec.ts` |

### Client portal (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | SOD-8: no internal or class-tagged field; only the client's company's published items | **Met** | `test_SOD_8_the_portal_answers_only_with_allowlisted_fields` and the other SOD-8 tests |
| 2 | A mobile approval in ≤ 1 min (J7); decisions bound to the version (N-4) | N-4 **Met**; time **Usability test** | `test_portal.py`; `portal.spec.ts`, `keyboard.spec.ts` (J7 in EN and AR, the phone's layout in the sweep) |
| 3 | Comments internal by default (N-19) | **Met** | `test_portal.py` |

### AI and automation (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | SOD-6, E-8, N-15 pass; AI eval gates: F1 ≥ 95%, safety subsets 100% | Rules **Met**; eval **Model run** | `test_ai.py`, `test_ai_proposals.py` (named after the rules in part 5c). `make ai-eval` has run only with the rehearsal stand-in (R1_SECURITY_ACCEPTANCE AI-01, AI-04). N-16 is R2 |
| 2 | Off by default; the disclosure shown; caps stop calls with a clear message | **Met** | `test_off_by_default_and_only_the_owner_turns_it_on_with_the_disclosure`, `test_the_monthly_cap_stops_questions_and_unanswered_ones_do_not_count`; `ai.spec.ts` |
| 3 | Automations idempotent; only notify or propose | **Met** | `test_automations.py`: each tells its people once per occasion (`test_a_missing_timesheet_reminds_its_person_once`, once a week for a project at risk, once per end date for a renewal); they send notifications and e-mails, and change no record |

### Analytics and dashboards (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | Every KPI tile drills down; read models reconcile nightly with zero unexplained drift | **Met** | `home.spec.ts` ("every tile leads to the records behind it"); the nightly reconciliation job, 4.0 s with no drift on the large tenant (PT-5) |
| 2 | J11 in ≤ 10 min; dashboards p95 < 1.5 s on the large tenant (PT-5) | p95 **Met locally** (173 ms); J11 **Usability test** | PERFORMANCE_BASELINE PT-5 |

### Legacy migration (R1)

| # | Criterion | State | Evidence |
| --- | --- | --- | --- |
| 1 | N-24: the validator's 25 checks pass on the agency's copy; review queue signed off; reconciliation equal before and after | **Met locally**; sign-off **Pilots** | `test_legacy_import*.py`; the pilot rehearsal on the demo company's copy, 14 Dec 2026: 25/25 checks, 17/17 reconciliation figures ([report](../migration/reports/pilot-rehearsal-2026-12-14.md)). Each agency signs its own review queue at cutover |
| 2 | Cutover freezes the legacy app first; source hash recorded before and after | **Met locally** for the hashes; the freeze is a cutover step | `make pilot-rehearsal` hashes the originals before and after; MIGRATION_STRATEGY §7 (T-0 freeze), [RUNBOOKS](../operations/RUNBOOKS.md) |

Client results and reports, and integrations, are R2.

## 2. Release-level criteria (§3)

| Area | Criterion | State | Evidence |
| --- | --- | --- | --- |
| Performance | PT-1..PT-6 met on staging at production size | **Met locally**: every target at the scenarios' sizes on this Mac; **Hosting** for staging | PERFORMANCE_BASELINE (PT-1..PT-6, 13–14 Dec 2026) |
| Availability | SLOs instrumented; alerting tested; restore drill in the quarter | Restore drill **Met locally**; SLOs and alerting **Hosting** | No metrics or alerting run locally (ADR-0012 places them in the hosted cells) |
| Security | SECURITY_TEST_PLAN §4; no open high or critical | **Partial**: every item passes but AI-01 and AI-04 (**Model run**) and AI-07's legal-basis review (this sign-off) | [R1_SECURITY_ACCEPTANCE](../security/R1_SECURITY_ACCEPTANCE.md); DAST: no high or medium alert |
| Accessibility | WCAG 2.2 AA automated checks clean; manual keyboard and screen-reader pass on the critical journeys, EN and AR | Automated **Met**; keyboard **Met** by machine; screen reader **not done** (a person with VoiceOver) | [ACCESSIBILITY_AND_LOCALIZATION_REVIEW](../quality/ACCESSIBILITY_AND_LOCALIZATION_REVIEW.md) |
| Localization | No missing keys; Arabic reviewed by a native reviewer; RTL baselines approved | Keys **Met**; native review **not done** (first pass done); baselines: **this sign-off** | Same review, §3 and §4 |

## 3. Release gates (QUALITY_GATES §G-REL)

| Gate | State | Evidence |
| --- | --- | --- |
| G-REL-1 Every journey on staging, EN and AR, 100% pass | **Met locally** | 100% pass on the local stack, in English and in Arabic: every screen (screenshots, axe, the sweep) and every R1 journey from start to finish, J1 to J9, J11, J12, J14 and J15 (S1.13 parts 5d-1 and 5d-2; J10 is R2, J13 R3). Staging needs hosting |
| G-REL-2 Authenticated DAST, no high finding | **Met locally** | `make dast`, 12 Dec 2026: no high or medium alert |
| G-REL-3 Security acceptance | **Partial** | As §2, Security |
| G-REL-4 Performance, no p95 more than 10% slower | **Met locally** | `make perf` against `performance-baseline.json` |
| G-REL-5 Restore drill in the quarter | **Met locally** | 14 Dec 2026 |
| G-REL-6 Product sign-off and release notes EN/AR | **This sign-off** | [R1_RELEASE_NOTES.en.md](R1_RELEASE_NOTES.en.md), [R1_RELEASE_NOTES.ar.md](R1_RELEASE_NOTES.ar.md) |
| G-REL-7 Canary, 10% for 30 min | **Hosting** | Nothing is deployed (ADR-0043) |

## 4. Open before pilots

| What | Who | Unblocks |
| --- | --- | --- |
| AI evaluation with a model | The product owner: memory for the local model, or a Claude key and the cost | AI §2.1, AI-01, AI-04 |
| Usability tests: J2 ≤ 10 min, J3 ≤ 20, J5 ≤ 3, J7 ≤ 1 (phone), J9 ≤ 45, J11 ≤ 10 | Pilot agencies' people, timed | The time targets |
| Screen-reader pass and native Arabic review | A person with VoiceOver; a native Arabic reviewer | §2 Accessibility, Localization |
| E-invoicing provider | The product owner (X2) | Finance §2.3 |
| Hosting | The product owner | Staging, SLOs, RPO, G-REL-7 |
| Pilot agencies; legal review of leave defaults and AI-07's legal basis | The product owner | Compliance, sign-offs at cutover |

## 5. Sign-off (DoD-11)

I verified the criteria above on the local stack, in English and Arabic, and accept R1 for pilot agencies with the open items of §4.

| | |
| --- | --- |
| Product owner | |
| Date | |
| Arabic screenshots approved (`frontend/e2e/tests/__screenshots__/*/*/*-ar-*.png`) | ☐ |
| Release notes approved, EN and AR | ☐ |
| Accepted open items (§4) | ☐ |
