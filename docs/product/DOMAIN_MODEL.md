# Domain model

This is a conceptual model, independent of technology. It defines bounded contexts, aggregates, key entities, invariants and domain events.

Physical schema, tenancy enforcement and storage are Phase Five decisions. The contexts are **modules of one product**, not a commitment to separate services; Gate 4 evaluates a modular monolith first.

Rule IDs reference [../audit/LEGACY_BUSINESS_WORKFLOWS.md](../audit/LEGACY_BUSINESS_WORKFLOWS.md) (L-, D-, A-, E-) and [USER_ROLES_AND_PERMISSIONS.md](USER_ROLES_AND_PERMISSIONS.md) (SOD-).

## 1. From the 30 candidate domains to bounded contexts

| # | Candidate domain (brief) | Context | Decision |
| --- | --- | --- | --- |
| 1 | Organizations & workspaces | **Tenancy** | In. Organization = tenant; legal entities inside it. No sub-workspaces at first; departments and teams suffice |
| 2 | Users & permissions | **Identity & Access** | In |
| 3, 4 | CRM & leads; contacts & companies | **CRM** | In (agency-grade, not a HubSpot replacement; HubSpot/Pipedrive sync later) |
| 5, 6 | Sales & opportunities; proposals & contracts | **Commercial** | In (core) |
| 7 | Client management | CRM (Client = Company with an active agreement) + **Client Portal** | In |
| 8 | Service catalogue | Commercial | In (core: drives pricing, templates and costing) |
| 9, 10 | Project management; task management | **Delivery** | In |
| 11, 12 | Resource planning; timesheets | **Resourcing & Time** | In (core) |
| 13 | Employee management | **People** (HR-lite) | In: profiles, positions, skills. No payroll |
| 14 | Attendance & leave | People | Leave and holidays in (capacity). Attendance clock-in **out** of the default scope (Gate 3 decision) |
| 15 | HR & recruitment | People | Evaluations and development in; ATS out; "hire → onboard" minimal |
| 16 | Finance & accounting | **Finance** | Billing-side finance in; general ledger **out** (integrate) |
| 17 | Invoicing & payments | Finance | In (core), with tax and e-invoicing |
| 18 | Expenses & budgets | Finance (expenses), Delivery (budgets) | In |
| 19 | Procurement | Finance | Later (purchase orders for production vendors, R3+) |
| 20 | Documents | **Files & Documents** | In (storage, versions, AI intake) |
| 21 | Internal approvals | **Approvals** (shared capability) | In: one approval engine reused by contexts |
| 22 | Notifications | **Collaboration & Notifications** | In |
| 23 | Calendar | Resourcing (schedule) + Integrations (Google/Microsoft) | In via integration; no standalone calendar product |
| 24 | Analytics & reporting | **Analytics** (read models) | In |
| 25 | Workflow automation | **Automation & AI** | In |
| 26 | AI assistant | Automation & AI | In |
| 27 | Client portal | **Client Portal** | In |
| 28 | Integrations | **Integrations** | In |
| 29 | Subscription & billing management | Tenancy (vendor side) | In (vendor billing; likely a payment provider) |
| 30 | Audit & activity logs | **Audit** | In |
| — | Client results (not in the brief's list; Gate 2 pillar 1) | **Client Results** | In (new context) |

## 2. Context map

```mermaid
flowchart LR
  subgraph Platform
    TEN[Tenancy] --- IAM[Identity & Access]
    AUD[Audit]
    INT[Integrations]
    FIL[Files & Documents]
    NOT[Collaboration & Notifications]
    APR[Approvals]
  end
  CRM[CRM] --> COM[Commercial]
  COM --> DEL[Delivery]
  COM --> FIN[Finance]
  DEL --> RT[Resourcing & Time]
  RT --> FIN
  PPL[People HR-lite] --> RT
  DEL --> RES[Client Results]
  RES --> POR[Client Portal]
  DEL --> POR
  FIN --> POR
  RT --> ANA[Analytics]
  FIN --> ANA
  RES --> ANA
  AI[Automation & AI] -. scoped queries and proposed commands .-> CRM & COM & DEL & RT & FIN & PPL & RES
```

**Integration style:** contexts publish **domain events** and expose **commands and queries**. No context writes another context's data directly. Every entity carries the tenant (`organization`), and every reference stays within one tenant.

## 3. Contexts, aggregates and invariants

### 3.1 Tenancy

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Organization** (tenant) | name, default locale (ar/en), default currency, timezone, status (trial/active/suspended/closed), plan | Exactly one per tenant; at least one Owner membership always (SOD-9) |
| **Legal Entity** | legal name (ar/en), country, tax registration numbers, base currency, invoice numbering sequence, e-invoicing profile | Invoices are issued by exactly one legal entity; numbering is gap-free per entity and series |
| **Subscription** | plan, seats, billing cycle, entitlements, usage counters (AI, storage, connectors) | Entitlements gate features at the API, not just the UI |
| **Tenant Policy** | work week, holiday calendars, leave policies, approval thresholds, data retention | Versioned with an effective date; past calculations use the policy in force then |

### 3.2 Identity & Access

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Identity** | email, authentication methods (password; SSO in R3), locale | Global; one identity may belong to several organizations |
| **Membership** | identity, organization, type (Staff/Contractor/Client), role templates, scopes, status | Client memberships link to exactly one client company (SOD-8) |
| **Role Template** | permissions, default scopes, sensitive classes, privileged flag | Guardrails in USER_ROLES §5; SOD invariants cannot be overridden |
| **Invitation**, **Session**, **API Token**, **Break-glass Grant** | expiry, scope, issuer | Break-glass ≤ 72 h, tenant-approved, audited (SOD-7) |

### 3.3 People (HR-lite)

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Employee Profile** | membership, employee number, department, team, position, seniority, manager, team lead, employment type, start/end, work schedule, capacity hours per week, compensation (`COMP`), personal data (`PERS`) | A reporting line cannot be circular; a team belongs to one department |
| **Organizational Unit** (ADR-0029) | kind (department, group, team), names (ar/en), parent, materialized path, function (sales) on departments; effective-dated placements (one current home unit per person) and leaderships (leads; delegates of at most 30 days) | A unit has one parent; departments are roots; a team belongs to one department; no cycles; at most 8 levels |
| **Position**, **Seniority**, **Skill** taxonomy | job titles (ar/en), required skills | — |
| **Skill Assessment** | person, skill, level, evidence, assessor, date | Unassessed means "unknown", never zero (legacy planner rule) |
| **Leave Request** | type, dates and part-days, units, approvals | No overlap; no self-approval (A-8, SOD-1); balance checked at the final approval; cross-year requests are allowed by splitting units per year (fixes the legacy limitation) |
| **Leave Balance Ledger** | entries (accrual, usage, adjustment, carryover) per person, type and year | Balance = sum of ledger entries; never edited in place |
| **Evaluation Cycle** | period, weights scheme, appeal window | Weights per template sum to 100% |
| **Evaluation** | subject, writer, approver, factors (KPIs with target, actual, weight, direction), score snapshot, status, version, parent | Rules E-1…E-7 and SOD-4; published versions are immutable; reevaluation creates a new version |
| **Appeal** | evaluation, reason, independent reviewer, decision | One open appeal per evaluation; filed within the window |
| **Development Plan** | person, gaps, actions, approver | Approved by HR or the Department Head; AI drafts only (SOD-6) |

### 3.4 CRM

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Company** | names (ar/en), industry, tax ID, addresses, owner, lifecycle (prospect/client/former) | Duplicate detection on normalized name, domain and tax ID (extends L-1, L-3) |
| **Contact** | person at a company, role, channels, portal eligibility | A contact belongs to one company; unique email per tenant |
| **Lead** | source, owner, team, qualification, interest (services), expected value | Duplicate check on email or phone (L-1); converts once (L-3) |
| **Opportunity** (Deal) | company, contacts, stage, probability, value and currency, expected close, services, **tentative demand** (effort by role) | Closing requires confirmation; Lost requires a reason (L-4); frozen after conversion (L-5) |
| **Activity** | type, links, due date, outcome | Links to at least one CRM record |
| **Pipeline**, **Stage**, **Source** | configuration | Stage outcome is one of Open, Won or Lost |

### 3.5 Commercial

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Service** (catalogue item) | name (ar/en), category, unit (hour/day/deliverable/month), default deliverables, **effort template by role**, project template | — |
| **Rate Card** | sell rates per role or service, per currency, validity dates | One active rate card per currency per scope (organization, client) at any date |
| **Proposal** (quote) | opportunity, legal entity, currency, lines (service, quantity, unit price, discount, tax code), versions, validity, terms | Edited only in Draft or Returned (L-6); discounts above the threshold need approval by another person (L-7, SOD-1); acceptance only when Approved (L-8) |
| **Agreement** (client contract) | company, legal entity, type (**fixed fee / time & materials / retainer**), currency, term, renewal, scope lines, billing schedule, payment terms, status | Approval required (L-10); approved terms are immutable; changes go through a Change Order (SOD-5) |
| **Retainer Allowance** (within an agreement) | per period: hours or deliverables by service, rollover rule, overage rate | Consumption is computed from approved time and approved deliverables |
| **Change Order** | agreement, scope delta, price delta, status, client approval | Applying it creates a new agreement version; the history is kept |

### 3.6 Delivery

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Project** | agreement (required for billable work; optional for internal projects), company, manager, template, phases, dates, budget (hours and money by role or phase), status | A billable project needs an approved agreement for the same client (L-11); closing needs completed tasks, deliverables and milestones (L-12) |
| **Task** | project or internal, assignee (optional: backlog allowed), team, estimate, due date, required skills, priority, dependencies, status (state machine) | Team-first assignment (D-1); planning edits by responsible roles only (D-3); dependency closure and no cycles (D-4); quality approval by a different person (D-5) |
| **Deliverable** | project, task, type (department workflow), versions and assets, internal review, client approval | Internal review by someone other than the contributor (D-6); required workflow fields (D-7); client approval goes through Portal Approval Requests |
| **Milestone**, **Risk** | dates, owner, mitigation | A risk owner must be a project member (D-9) |
| **Project Template** | phases, tasks, deliverables, effort by role, linked to a service | — |

### 3.7 Resourcing & Time

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Capacity Profile** | person, weekly hours, work week, holidays, approved leave | Approved leave reduces capacity and never affects performance (legacy planner rule) |
| **Booking** (allocation) | person or role placeholder, project or opportunity (tentative), hours per period, confidence (confirmed/tentative) | Tentative bookings from opportunities are kept separate from confirmed bookings in every report (legacy capacity rule) |
| **Time Entry** | person, task or project, date, hours, billable flag, notes, rate snapshot (sell and cost role rate) | Hours > 0; at most 24 per person per day (D-8); logged only by the assignee or their PM; locked once its timesheet is approved |
| **Timesheet** | person, week, status (open/submitted/approved/rejected), approver | No self-approval (SOD-1); approval locks entries; reopening requires a reason and is audited |

### 3.8 Finance (billing side)

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Invoice** | legal entity, company, agreement, currency, FX rate snapshot, lines (source: milestone, retainer period, approved time, expense rebill, change order; tax code), totals, due date, status (draft/issued/partially paid/paid/void), e-invoice submission | Agreement approved and same currency (L-13); **issued means immutable**, corrections via credit note (SOD-5); tax computed per line from tax codes at issue; gap-free number per entity and series |
| **Credit Note** | invoice reference, lines, reason | Total never exceeds the invoice's remaining value; Finance Manager only |
| **Payment** (receipt) | company, amount, currency, date, reference, allocations to invoices | Reference unique per company; allocation ≤ invoice balance (L-14); unallocated amounts carried as client credit |
| **Expense** | person, project, category, amount, currency, receipt file, billable (rebill) flag, approval | No self-approval; policy limits; rebillable expenses flow to invoice lines once |
| **Vendor Bill** (production vendors) | vendor, project, lines, status | Payment execution is out of scope (accounting integration) |
| **Tax Code**, **FX Rate**, **Cost Rate** (by role) | effective dates | Rates are historical; past documents keep their snapshot |
| **E-Invoice Submission** | invoice, provider, payload hash, status, authority IDs, errors | Re-submission is idempotent; the authority's acceptance is required before the invoice is final where the regime demands it (ETA/ZATCA) |

### 3.9 Client Results

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Campaign** | company, project or agreement, channels, objective, flight dates, **client media budget** (separate from fees, L-16) | Media spend never counts as agency revenue |
| **Channel Connection** | platform (Meta, Google Ads, TikTok, GA4, LinkedIn…), external account, authorization, sync status | Belongs to one client company; credentials held by Integrations |
| **Metric Observation** | connection, date, metric, value, dimensions | Facts only (append or replace per date); provenance recorded |
| **Goal / KPI Target** | client, metric, target, period | — |
| **Client Report** | period, sections (results, work delivered, next steps), narrative, status (draft/internal review/published) | Every number traces to observations or delivery records; AI drafts, a human publishes (SOD-6) |

### 3.10 Client Portal

| Aggregate | Key attributes | Invariants |
| --- | --- | --- |
| **Portal Space** | client company, branding, enabled modules | One per client company |
| **Approval Request** | subject (deliverable version, proposal, change order), approvers, due date, decision, comments | The decision is recorded against an exact version; changing the asset requires a new request |
| **Client Request** | type, description, attachments, status, linked task or change order | — |

### 3.11 Shared and platform contexts

- **Approvals:** generic approval chains with steps, delegates, thresholds and SLA reminders. Used by leave, timesheets, expenses, discounts, contracts, invoices (threshold) and development plans. SOD-1 is checked centrally.
- **Files & Documents:** file, version, storage key, scan status, classification, link to any entity, AI intake (classify → extract → review → apply as draft; the legacy pipeline design).
- **Collaboration & Notifications:** comments (internal vs client-visible), mentions, followers, notification preferences (in-app, email, push), digest.
- **Automation & AI:**
  - Automation rule (trigger, conditions, actions; idempotency key), run log.
  - AI conversation, tool call log, proposal (dry run → confirm), recommendations.
  - Usage metering against entitlements.
- **Integrations:** connection, credentials vault reference, sync job, external ID map, webhook subscriptions, MCP exposure, which respects permissions.
- **Audit:** immutable audit event (actor, membership, action, entity, before/after with sensitive classes redacted, reason, request ID). Security events are kept separately.
- **Analytics:** read models only. Client profitability, utilization, retainer burn, pipeline, capacity forecast, results vs goals.

## 4. Core entity relationships

```mermaid
erDiagram
  ORGANIZATION ||--o{ LEGAL_ENTITY : has
  ORGANIZATION ||--o{ MEMBERSHIP : has
  IDENTITY ||--o{ MEMBERSHIP : holds
  MEMBERSHIP ||--o| EMPLOYEE_PROFILE : "staff only"
  MEMBERSHIP }o--o| COMPANY : "client users"
  COMPANY ||--o{ CONTACT : employs
  COMPANY ||--o{ OPPORTUNITY : has
  LEAD |o--o| OPPORTUNITY : "converts to"
  OPPORTUNITY ||--o{ PROPOSAL : "versions"
  PROPOSAL ||--o| AGREEMENT : "accepted into"
  COMPANY ||--o{ AGREEMENT : signs
  LEGAL_ENTITY ||--o{ AGREEMENT : contracts
  AGREEMENT ||--o{ CHANGE_ORDER : amends
  AGREEMENT ||--o{ RETAINER_PERIOD : allows
  AGREEMENT ||--o{ PROJECT : funds
  SERVICE ||--o{ PROPOSAL_LINE : priced
  PROJECT ||--o{ TASK : contains
  PROJECT ||--o{ DELIVERABLE : produces
  PROJECT ||--o{ BOOKING : staffs
  OPPORTUNITY ||--o{ BOOKING : "tentative"
  EMPLOYEE_PROFILE ||--o{ BOOKING : assigned
  TASK ||--o{ TIME_ENTRY : logs
  TIMESHEET ||--o{ TIME_ENTRY : groups
  AGREEMENT ||--o{ INVOICE : bills
  INVOICE ||--o{ INVOICE_LINE : has
  INVOICE ||--o{ CREDIT_NOTE : corrected_by
  PAYMENT ||--o{ ALLOCATION : splits
  ALLOCATION }o--|| INVOICE : settles
  COMPANY ||--o{ CAMPAIGN : runs
  CAMPAIGN ||--o{ CHANNEL_CONNECTION : measured_by
  CHANNEL_CONNECTION ||--o{ METRIC_OBSERVATION : yields
  COMPANY ||--o{ CLIENT_REPORT : receives
  DELIVERABLE ||--o{ APPROVAL_REQUEST : "client approval"
  EMPLOYEE_PROFILE ||--o{ EVALUATION : subject
  EMPLOYEE_PROFILE ||--o{ LEAVE_REQUEST : requests
```

## 5. Domain events (initial catalogue)

| Event | Raised by | Typical consumers |
| --- | --- | --- |
| `LeadConverted` | CRM | Commercial, Analytics |
| `OpportunityStageChanged` / `OpportunityWon` / `OpportunityLost` | CRM | Resourcing (tentative bookings), Analytics, Automation |
| `ProposalSubmittedForApproval`, `ProposalApproved`, `ProposalAcceptedByClient` | Commercial | Approvals, Portal, CRM |
| `AgreementApproved`, `AgreementAmended` (change order applied), `AgreementRenewalDue` | Commercial | Delivery (project creation), Finance (billing schedule), Automation |
| `ProjectCreated`, `ProjectClosed` | Delivery | Resourcing, Analytics |
| `TaskAssigned`, `TaskStatusChanged`, `TaskOverdue` | Delivery | Notifications, Automation (deadline risk) |
| `DeliverableSubmitted`, `DeliverableApprovedInternally`, `ClientApprovalDecided` | Delivery / Portal | Notifications, Commercial (retainer consumption), Results report |
| `LeaveApproved`, `LeaveCancelled` | People | Resourcing (capacity) |
| `TimesheetSubmitted`, `TimesheetApproved`, `TimesheetReopened` | Resourcing & Time | Finance (billable time), Commercial (retainer burn), Analytics |
| `BudgetThresholdCrossed`, `RetainerAllowanceThresholdCrossed` | Analytics / Commercial | Notifications, Automation (suggest a change order) |
| `InvoiceIssued`, `EInvoiceAccepted`, `EInvoiceRejected`, `InvoiceOverdue`, `PaymentAllocated`, `CreditNoteIssued` | Finance | Portal, Notifications, Integrations (accounting sync), Analytics |
| `MetricsSynced`, `GoalAtRisk` | Client Results | Reports, Automation |
| `EvaluationSubmitted`, `EvaluationApproved`, `EvaluationPublished`, `AppealFiled`, `AppealDecided` | People | Notifications, Audit |
| `MembershipRoleChanged`, `PrivilegedGrantRequested`, `BreakGlassGranted` | Identity & Access | Audit, Security notifications to Owners |

## 6. Ubiquitous language (selected)

| Term | Meaning (not to be confused with) |
| --- | --- |
| **Agreement** | Client-facing commercial contract (not an employment contract; the legacy used "contracts" for both) |
| **Retainer** | Agreement type with a recurring fee and allowance per period |
| **Allowance** | Hours or deliverables included per retainer period |
| **Change order** | Approved amendment to scope or price of an agreement |
| **Booking** | Planned allocation of a person or role to work (tentative or confirmed) |
| **Timesheet** | Weekly set of time entries submitted for approval |
| **Media budget / spend** | The client's advertising money; never agency revenue |
| **Margin** | Recognized fee revenue minus cost (role-rate time cost + direct costs) for a scope and period |
| **Publish** | Make visible to a client in the portal, or to an employee for evaluations |
