# Product roadmap

The roadmap is ordered by **outcome and dependency**, not by dates. Durations are **indicative only**. They assume a team of about 6–8 engineers plus design and product. They will be re-estimated at Gate 7 (implementation roadmap), once the stack and architecture are approved.

Requirement IDs refer to [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md).

## Overview

```mermaid
flowchart LR
  G[Gates 3–7: design & validation] --> R0[R0 Foundation]
  R0 --> R1[R1 Pilot MVP: agency core, Egypt]
  R1 --> R2[R2 Results loop + integrations + KSA]
  R2 --> R3[R3 Foresight + people + enterprise]
  R3 --> R4[R4 Scale & expansion]
  V[Validation interviews / prototype] -.informs.-> R1
  P[Pilot agencies 3–5] -.feedback.-> R2
```

## Now: design gates and validation (in parallel)

| Track | Output | Gate |
| --- | --- | --- |
| Product validation | 15–20 interviews; stack and spend survey; competitor trials; clickable prototype of the Client 360 view and the capacity-aware proposal; pricing test | Updates Gate 3 artefacts before R1 scope freeze |
| Technology and architecture | Stack evaluation, ADRs, target architecture, multi-tenancy design, security architecture | Gate 4 |
| Data | Database architecture; legacy migration mapping and validation scripts | Gate 5 |
| UX | Design system, information architecture, screen specs (Arabic and English) | Gate 6 |
| Delivery plan | Vertical-slice plan, team, CI quality gates | Gate 7 |
| Partnerships | E-invoicing provider (Egypt); connector partner shortlist; accounting integrations shortlist | Before R1 (Egypt e-invoicing), R2 (others) |

## R0 — Foundation (indicative 8–10 weeks)

**Goal:** a deployable, secure, multi-tenant skeleton that every later slice builds on.

- Tenancy and organization, legal entity basics (FR-TEN-01).
- Identity: login, password reset, invitations, sessions, memberships, role templates, scopes, sensitive classes (FR-IAM-01…03).
- Policy layer with the matrix tests; SOD framework (USER_ROLES).
- Audit and security event logs (FR-AUD-01, FR-AUD-02).
- Files (scan, versions), notifications (in-app and email), approvals engine skeleton.
- Application shell: navigation, design system, Arabic and English with RTL.
- CI/CD, environments, observability, backups with restore drill, infrastructure as code.
- Thin vertical slice for proof: companies and contacts, end to end with isolation tests.

**Exit criteria:**

- Cross-tenant test suite green.
- Restore drill passed.
- MFA enforced for privileged roles (removed in R1 by ADR-0058).
- One slice deployed to staging, both languages.

## R1 — Pilot MVP: agency core for Egypt (indicative 5–7 months, in vertical slices)

**Goal:** a pilot agency can run sell → deliver → bill → measure margin without spreadsheets.

Slices, in order (each fully done: backend, UI, permissions, tests, docs):

1. **People basics and capacity:** profiles, organization structure, leave with ledger and approvals, holidays (FR-PPL-01, 02; FR-RES-01).
2. **CRM to agreement:**
   - Leads, opportunities and companies (FR-CRM-01…05).
   - Service catalogue and rate cards (FR-COM-01, 02).
   - Proposals, agreements (fixed / time & materials / retainer) and change orders (FR-COM-03, 05, 06).
3. **Delivery:** projects from templates, tasks, deliverables and internal review, risks (FR-DEL-01…05).
4. **Resourcing and time:** scheduler (confirmed and tentative), time entry, timesheets with approval and lock (FR-RES-02, FR-TIM-01, 02).
5. **Billing:**
   - Tax codes, invoice runs, invoices and credit notes, multi-currency (FR-FIN-01…03, 07).
   - Payments and allocation (FR-FIN-06).
   - **ETA e-invoicing via provider** (FR-FIN-04).
   - Expenses (FR-FIN-08).
6. **Client portal v1:** branding, invites, approvals (deliverables, proposals, change orders), invoices (FR-POR-01…03, FR-DEL-04).
7. **Profitability and dashboards:** margin, budget and retainer burn, utilization, role dashboards (FR-ANA-01…05).
8. **AI v1 and automations:** scoped assistant, proposals, metering and caps; built-in automations (FR-AI-01…03, FR-AUT-01).
9. **Subscription and entitlements, tenant export, break-glass** (FR-TEN-03…05, FR-IAM-06).
10. **Onboarding:** template packs from the legacy content; CSV import; legacy Northstar import (FR-MIG-01).

**Exit criteria:**

- 3–5 pilot agencies live for at least 6 weeks.
- At least 1 month-end closed in-product per pilot, with ETA-accepted invoices.
- Weekly margin view used by every pilot owner.
- Zero severity-1 incidents.
- NFR performance targets met on pilot-scale data.

## R2 — Results loop, integrations and KSA (indicative 4–6 months)

**Goal:** deliver pillar 1 (results plus profitability) and remove re-keying.

- Channel connections via a partner; metric observations; goals; **Client 360**; client reports with AI narrative; portal results (FR-CR-01…04, FR-POR-04, 05).
- Accounting sync: Xero and QuickBooks, plus at least one regional option (FR-FIN-10).
- Google and Microsoft calendar and email; Slack and Teams (FR-INT-02, FR-CRM-04).
- Public API, webhooks and an MCP server (FR-INT-01, FR-AI-04).
- Proofing annotations (FR-DEL-06); e-signature (FR-COM-07); push notifications.
- **ZATCA Phase 2** (FR-FIN-05) before the first KSA customer.
- AI time pre-fill; document intake; vendor bills; payroll export; skills (FR-TIM-03, FR-FIL-02, FR-FIN-09, FR-PPL-06, FR-PPL-03).
- General availability (GA) in Egypt.

**Exit criteria:**

- At least 50% of active tenants with at least one connected channel.
- At least one published client report per client per month at pilot agencies.
- Accounting sync error rate below 0.5%.
- First KSA tenant live with ZATCA-accepted invoices.

## R3 — Foresight, people and enterprise (indicative 4–6 months)

**Goal:** differentiators that compound with data (D1–D4) and the governed people layer.

- Capacity-aware proposals (FR-COM-04); scope-creep detection (FR-COM-08); estimate calibration (FR-ANA-06); client health score (FR-ANA-07).
- Allocation recommendations (FR-RES-03).
- **Evaluations with full governance** (FR-PPL-04); development plans (FR-PPL-05).
- Automation builder (FR-AUT-02); SSO and SCIM (FR-IAM-05); payment links (FR-FIN-11).
- UAE readiness: VAT and e-invoicing per the regime then in force (to be researched).

**Exit criteria:** each foresight feature has a measured accuracy or benefit on pilot data, defined before build (NFR-AI-01 evaluation sets).

## R4 — Scale and expansion (later; scope set by data)

Purchase orders; multi-entity consolidation reporting; marketplace and partner apps; native mobile apps if demand is proven; additional countries and languages; benchmarks across tenants (opt-in, anonymized).

## Legacy Northstar during the transition

- **Feature freeze** (Gate 1 recommendation). Security fixes only, and only if real users rely on it.
- The legacy rule catalogue and tests become the acceptance tests of the matching R1 and R3 slices.
- Retire it once the pilot tenant that replaces it has completed one month-end in the new platform. The legacy import (FR-MIG-01) has to be reconciled before that.

## Decision points that can change this roadmap

| When | Decision | Possible change |
| --- | --- | --- |
| After the validation interviews | Are pillars 1 and 2 top pains? | Swap R2 and R3 emphasis; reduce R1 scope |
| Gate 4 | Stack, connector partner, hosting and residency | Durations; KSA timing |
| R1 pilot review | Pricing and value metric | Entitlements and plans |
| Before KSA launch | ZATCA wave applicability for target customers | R2 ordering |

## Gate 3 decisions requested

1. Approve the product definition (vision, segments, principles, non-goals).
2. Approve the role model and SOD invariants, including the fix for the legacy privilege escalation.
3. Approve the HR-lite boundaries. Confirm the exclusions: attendance clock-in, payroll calculation, ATS, complaints, surveys, termination.
4. Approve the domain model and the lifecycle workflows as the baseline for architecture (Gate 4).
5. Approve the roadmap shape (R0–R3), with durations treated as indicative until Gate 7.
