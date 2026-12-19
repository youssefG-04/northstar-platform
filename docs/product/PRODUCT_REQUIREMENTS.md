# Product requirements

Scope follows [PRODUCT_VISION.md](PRODUCT_VISION.md) (HR-lite), [DOMAIN_MODEL.md](DOMAIN_MODEL.md) and [BUSINESS_WORKFLOW_MAP.md](BUSINESS_WORKFLOW_MAP.md).

- **Release tag:** see [PRODUCT_ROADMAP.md](PRODUCT_ROADMAP.md). R0 = foundation, R1 = pilot MVP, R2 = results loop, R3 = foresight.
- **Priority:** **M** must, **S** should, **C** could, within the release.
- **Acceptance:** rule IDs such as L-13 or SOD-1 are acceptance criteria in their own right; each becomes automated tests (Phase Ten).
- This document states *what*, not *how*. Technology choices belong to Gate 4.

## 1. Platform, tenancy and identity

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-TEN-01 | Self-serve and vendor-assisted tenant creation, with organization, first legal entity, locale, currency and timezone | R0 | M | Tenant usable without vendor intervention; data isolated (NFR-SEC-01) |
| FR-TEN-02 | Multiple legal entities per organization, each with its own tax IDs, base currency, numbering series and e-invoicing profile | R1 | M | An invoice is always issued by exactly one entity; numbering gap-free per series |
| FR-TEN-03 | Subscription plans, seats, entitlements and usage counters (AI, storage, connectors) enforced at the API | R1 | M | Disabled feature returns an explicit "not in plan" error, never partial data |
| FR-TEN-04 | Versioned tenant policies (work week, holidays, leave, approval thresholds, retention) with effective dates | R1 | M | Recalculating a past period uses the policy in force then |
| FR-TEN-05 | Tenant data export (all records and files, machine-readable) and tenant closure with a retention countdown | R1 | M | Export completes for a 100-user tenant (NFR-PERF-04); closure purges after the retention period |
| FR-IAM-01 | Global identity; email/password with breach-password check; **sign-in with e-mail and password only, no second factor** (ADR-0058, 19 Dec 2026) | R0 | M | Every role signs in with e-mail and password; step-up re-enters the password |
| FR-IAM-02 | Self-service password change and reset; invitations; session list and revocation | R0 | M | Fixes legacy TD-05 |
| FR-IAM-03 | Membership types Staff, Contractor and Client; multiple role templates per membership; scopes; sensitive classes | R0 | M | Matrix tests generated from USER_ROLES §6 |
| FR-IAM-04 | Role template editor within the guardrails (USER_ROLES §5) | R1 | S | Privileged permissions are grantable only by an Owner (SOD-2) |
| FR-IAM-05 | SSO (SAML/OIDC) and SCIM provisioning | R3 | S | Enterprise tier |
| FR-IAM-06 | Break-glass support access (SOD-7) | R1 | M | Tenant sees every support read in its audit log |
| FR-AUD-01 | Immutable audit of every create, update, approve, export, permission change and AI execution, with sensitive values redacted | R0 | M | Audit cannot be edited by any role; queries respect scope |
| FR-AUD-02 | Separate security event log (logins, failed access, privileged grants) visible to Owners | R0 | M | — |

## 2. CRM and commercial

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-CRM-01 | Companies and contacts with bilingual names, duplicate detection (normalized name, domain, tax ID, email) and merge | R1 | M | L-1, L-3 |
| FR-CRM-02 | Leads with sources, owner and team scoping, qualification, conversion to company, contact and opportunity | R1 | M | L-1…L-3 |
| FR-CRM-03 | Opportunities with configurable pipelines and stages, probability, expected value by currency, selected services, **tentative demand by role** | R1 | M | L-4, L-5; tentative demand derived from service effort templates |
| FR-CRM-04 | Activities (call, meeting, email, task), with Google/Microsoft calendar and email logging | R1 / R2 | M / S | Calendar sync in R2 |
| FR-CRM-05 | CSV import (validated, all-or-nothing per batch) and export (formula-injection safe) | R1 | M | Legacy import and export behaviour |
| FR-CRM-06 | HubSpot and Pipedrive two-way sync of companies, contacts and deals | R2 | C | — |
| FR-COM-01 | Service catalogue: bilingual, units, default deliverables, effort template by role, linked project template | R1 | M | — |
| FR-COM-02 | Rate cards per currency and optional client override, with validity dates; role cost rates (Finance only) | R1 | M | `COST` never reveals `COMP` |
| FR-COM-03 | Proposal builder: lines from the catalogue, discounts, tax codes, versions, approval, branded bilingual PDF, client acceptance in the portal | R1 | M | L-6…L-8, SOD-1 |
| FR-COM-04 | Capacity check on proposals: deliverability against confirmed and tentative bookings for the proposed dates | R3 | S | D1; shows conflicts by role and week |
| FR-COM-05 | Agreements: fixed fee, time & materials, retainer (allowance, rollover, overage rate), billing schedule, payment terms, renewal reminders, approval | R1 | M | L-9, L-10, SOD-5 |
| FR-COM-06 | Change orders with internal approval, client approval and agreement versioning | R1 | M | Workflow 2.2 |
| FR-COM-07 | E-signature for proposals and agreements (provider integration) | R2 | S | — |
| FR-COM-08 | Scope-creep detection that proposes change orders | R3 | C | D2; proposal only (SOD-6) |

## 3. Delivery, resourcing and time

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-DEL-01 | Projects from templates (phases, tasks, deliverables, budget by role); internal non-billable projects | R1 | M | L-11, L-12 |
| FR-DEL-02 | Tasks: list, board, timeline and calendar views; dependencies; backlog (unassigned); required skills; explicit status state machine | R1 | M | D-1…D-5; one "done" state (fixes TD-16) |
| FR-DEL-03 | Deliverables with department workflow fields, versions and files, internal review | R1 | M | D-6, D-7 |
| FR-DEL-04 | Client approval of deliverable versions in the portal (approve, request changes, comment on the asset) | R1 | M | Decision bound to a version |
| FR-DEL-05 | Risks, milestones, project health (schedule, budget, approvals) | R1 | S | D-9 |
| FR-DEL-06 | Visual proofing (annotations on images, PDF and video timestamps) | R2 | S | — |
| FR-RES-01 | Capacity profiles from work schedules, holidays and approved leave | R1 | M | Workflow 2.3 |
| FR-RES-02 | Resource scheduler: bookings by person or role per week; confirmed vs tentative; utilization; conflict detection | R1 | M | Tentative never mixed into confirmed totals |
| FR-RES-03 | Allocation recommendations (skills, capacity, fairness) as proposals | R3 | S | Legacy planner rules; SOD-6 |
| FR-TIM-01 | Time entry: timer, manual and weekly grid; billable flag; notes; mobile-friendly | R1 | M | D-8 |
| FR-TIM-02 | Weekly timesheets with submit, approve, reject and reopen; reminders and escalation; period lock | R1 | M | SOD-1; reopening audited |
| FR-TIM-03 | AI pre-fill of time from calendar and activity (user confirms) | R2 | S | Proposal only |

## 4. Finance (billing side)

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-FIN-01 | Tax codes per legal entity (VAT rates, exemptions, withholding where applicable); tax computed per line at issue | R1 | M | Totals reconcile to the cent across lines |
| FR-FIN-02 | Invoice run: drafts from billing schedules, retainer periods (fee + approved overage), approved time & materials time, rebillable expenses, change orders | R1 | M | Nothing billed twice; every line traces to its source |
| FR-FIN-03 | Invoices: bilingual PDF, gap-free numbering, issue approval threshold, immutable once issued, credit notes | R1 | M | L-13, SOD-5 |
| FR-FIN-04 | **Egypt ETA e-invoicing** via an accredited provider, with submission status, rejection handling and idempotent resubmission | R1 | M | Accepted UUID stored; rejected invoices cannot be marked final |
| FR-FIN-05 | **KSA ZATCA Phase 2** via provider | R2 | M | Required before KSA launch (wave deadlines) |
| FR-FIN-06 | Payments: record, allocate to multiple invoices, unallocated credit, overdue reminders | R1 | M | L-14 |
| FR-FIN-07 | Multi-currency with FX rate snapshot at issue; reporting in base currency with the source currency retained | R1 | M | No silent conversion; rate source recorded |
| FR-FIN-08 | Expenses with receipt capture, AI extraction (draft), approval and rebill | R1 | S | SOD-1 |
| FR-FIN-09 | Vendor bills for production vendors linked to projects (cost only; no payment execution) | R2 | S | — |
| FR-FIN-10 | Accounting sync: Xero and QuickBooks; regional options (Odoo, Zoho Books, others to evaluate) | R2 | M | Invoices, credit notes and payments sync once (external ID map) |
| FR-FIN-11 | Online payment links on invoices (provider) | R3 | C | — |
| FR-FIN-12 | Purchase orders | R3+ | C | — |

## 5. Profitability, results and reporting

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-ANA-01 | Profitability by client, agreement, project, service and period, using role cost rates and direct costs; excludes media spend | R1 | M | L-15, L-16; "unavailable" when inputs are missing |
| FR-ANA-02 | Budget burn and retainer allowance burn, with thresholds and alerts | R1 | M | Events at 80% and 100% |
| FR-ANA-03 | Utilization (billable vs capacity) by person, role, team and department | R1 | M | Leave excluded from denominator |
| FR-ANA-04 | Pipeline, win rate, forecast (weighted) with snapshot comparison | R1 | S | Legacy forecast snapshots |
| FR-ANA-05 | Role dashboards (owner, ops, sales, AM, PM, finance, HR, team member) with date ranges, comparisons, drill-down, empty/loading/error states | R1 | M | No figure without a source query |
| FR-CR-01 | Channel connections (Meta, Google Ads, GA4, TikTok, LinkedIn, Snapchat) via a connector partner; daily metric observations | R2 | M | Provenance and sync status visible |
| FR-CR-02 | Client goals and KPI targets; results vs goals | R2 | M | — |
| FR-CR-03 | **Client 360 view: results + work delivered + margin + invoices + approvals** | R2 | M | Pillar 1 |
| FR-CR-04 | Client reports: template, AI-drafted narrative, internal review, publish to portal, bilingual PDF | R2 | M | Every number traceable; SOD-6 |
| FR-ANA-06 | Estimate calibration (historical estimate error by service and role) applied to proposals and budgets | R3 | S | D3 |
| FR-ANA-07 | Client health score (retainer burn, margin trend, approval cycle time, results, payment behaviour) | R3 | S | D4; explainable components |

## 6. People (HR-lite)

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-PPL-01 | Employee profiles, departments, teams, positions, seniorities, reporting lines, work schedules; sensitive classes | R1 | M | No circular reporting; `COMP`, `PERS` and `HLTH` enforcement |
| FR-PPL-02 | Leave types and policies, balance ledger (accrual, carryover, adjustment), approval chains, cancellation and reversal, holiday calendars per legal entity | R1 | M | A-7, A-8, workflow 2.3 |
| FR-PPL-03 | Skills taxonomy and assessments with evidence; "unknown" ≠ zero | R2 | S | — |
| FR-PPL-04 | Evaluation cycles: templates and weights, KPIs, leader writes, independent approval, publication, appeals, reevaluation versions | R3 | M | E-1…E-8, SOD-4 |
| FR-PPL-05 | Development plans (AI-drafted, approved by HR or the Department Head) | R3 | S | SOD-6 |
| FR-PPL-06 | Payroll export (approved leave, unpaid units, overtime records) to payroll providers or CSV | R2 | S | No payroll calculation in-product |
| FR-PPL-07 | Attendance clock-in/out with geofence | — | Gate 3 decision | Default: out of scope |

## 7. Client portal

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-POR-01 | Branded portal per client (logo, colours), bilingual; invite client users | R1 | M | SOD-8 |
| FR-POR-02 | Approvals inbox (deliverables, proposals, change orders) | R1 | M | Version-bound decisions |
| FR-POR-03 | Invoices and statements; download PDF; payment status | R1 | M | — |
| FR-POR-04 | Client requests (briefs, issues) linked to tasks or change orders | R2 | S | — |
| FR-POR-05 | Published results dashboards and reports | R2 | M | Only published items visible |

## 8. Collaboration, automation, AI and integrations

| ID | Requirement | Rel | Pri | Acceptance |
| --- | --- | --- | --- | --- |
| FR-COL-01 | Comments (internal vs client-visible), mentions, followers, notifications (in-app, email; push in R2), digests | R1 | M | Client-visible flag explicit; default is internal |
| FR-FIL-01 | Files with versions, preview, malware scan, link to any entity, size limits per plan | R1 | M | Unscanned files are not downloadable |
| FR-FIL-02 | AI document intake (invoices, receipts, contracts, briefs, CVs) → review → apply as draft | R2 | S | Legacy pipeline rules |
| FR-AUT-01 | Built-in automations: deadline risk, timesheet reminders, retainer and budget thresholds, overdue invoices, renewal reminders, stale opportunities | R1 | M | Idempotent; recommendations or notifications only |
| FR-AUT-02 | Automation builder (trigger, condition, action) with a safe action catalogue | R3 | S | Same permission and SOD checks as users |
| FR-AI-01 | AI assistant: scoped read tools across contexts; answers separate facts, calculations, predictions and recommendations, with sources | R1 | M | Never exceeds the user's rights; injection-flagged inputs |
| FR-AI-02 | AI proposals for writes (dry run → confirm → execute → audit) | R1 | M | SOD-6 |
| FR-AI-03 | Usage metering, per-tenant caps, fair-use allowance, provider configuration, data-processing disclosure | R1 | M | Hard cap stops calls with a clear message |
| FR-AI-04 | MCP server exposing scoped tools to customers' own AI clients | R2 | S | Same policy layer as the API |
| FR-INT-01 | Public REST API (OpenAPI) with API tokens and scopes; webhooks for domain events | R2 | M | Rate-limited; tenant-scoped tokens |
| FR-INT-02 | Google Workspace and Microsoft 365 (SSO later, calendar, email logging, Drive/OneDrive links); Slack and Teams notifications | R2 | M | — |
| FR-MIG-01 | Import from legacy Northstar SQLite (people, organization, CRM, agreements, projects, tasks, time, invoices, payments) with a reconciliation report | R1 | S | Gate 5 mapping; counts and money totals reconcile |

## 9. Non-functional requirements

| ID | Area | Requirement (initial targets; finalize at Gate 4 and 5) |
| --- | --- | --- |
| NFR-SEC-01 | Tenant isolation | Enforced in the data layer, not only in application code. Automated cross-tenant tests on every endpoint, export, search, file, AI tool and analytics query |
| NFR-SEC-02 | Authentication | E-mail and password only (no MFA, ADR-0058); session idle and absolute timeouts; credential-stuffing protection; distributed rate limits |
| NFR-SEC-03 | Data protection | TLS 1.2+ in transit; encryption at rest for databases, backups and files; secrets in a managed vault; field-level protection for `COMP`, `PERS` and `HLTH` |
| NFR-SEC-04 | Application security | OWASP ASVS L2 target; dependency and container scanning in CI; annual third-party penetration test before GA |
| NFR-SEC-05 | Privacy | Egypt PDPL and KSA PDPL readiness; GDPR for EU clients' data; DPA template; subprocessor list including the AI provider; data residency options evaluated at Gate 4 |
| NFR-REL-01 | Availability | 99.9% monthly for the core app (GA); RPO ≤ 15 min, RTO ≤ 4 h; tested restore quarterly |
| NFR-PERF-01 | Latency | p95 < 300 ms for reads and < 600 ms for writes at 200 concurrent users per tenant; dashboards p95 < 1.5 s on 3 years of data for a 150-person tenant |
| NFR-PERF-02 | Scale | Design for 2,000 tenants and 100k users in year 3 without re-architecture (assumption to revisit) |
| NFR-PERF-03 | Query discipline | No unbounded list endpoints; cursor pagination; N+1 detection in CI (lesson from Gate 1 TD-03) |
| NFR-PERF-04 | Batch | Invoice run for 200 agreements < 60 s; full tenant export for 100 users < 15 min |
| NFR-I18N-01 | Localization | Arabic and English parity for UI, emails, PDFs and portal; RTL layout; Arabic numerals optional; Hijri date display optional (KSA) |
| NFR-A11Y-01 | Accessibility | WCAG 2.2 AA for staff and portal UIs |
| NFR-OBS-01 | Operability | Structured logs without PII, metrics, traces, per-tenant usage; alerting; status page |
| NFR-MAINT-01 | Maintainability | Module boundaries per context; contract tests between modules; ≥ 80% coverage on domain rules; every rule ID has a test |
| NFR-DATA-01 | Data integrity | Money in minor units with currency; typed timestamps with timezone; immutable financial documents; audit for every mutation |
| NFR-AI-01 | AI governance | Provider abstraction; no training on customer data (contractual); prompt-injection defences; per-tenant cost caps; evaluation datasets before each AI feature ships |
| NFR-COMP-01 | Compliance | E-invoicing via accredited providers per country; tax configuration per legal entity; financial record retention per country (configurable, default 10 years) |

## 10. Assumptions and open questions (for Gate 3)

1. **Validation:** the beachhead, pains and pricing remain hypotheses until the interviews. The R1 scope may shift.
2. **Attendance clock-in** (FR-PPL-07): include or exclude? The default is exclude.
3. **Legacy-only capabilities:** payroll calculation, recruitment ATS, complaints, surveys and termination are excluded by default. Confirm.
4. **Connector partner** for ad-platform data (R2): build vs partner is decided at Gate 4. Partner is recommended.
5. **E-invoicing provider** selection for Egypt (R1) and KSA (R2): shortlist from the Gate 2 validation plan.
6. **Data residency:** whether Egyptian or Saudi customers require in-country hosting. Legal input is needed.
