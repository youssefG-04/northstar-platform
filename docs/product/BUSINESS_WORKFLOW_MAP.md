# Business workflow map

These are the target workflows. Each stage lists:

- the actors;
- the system behaviour;
- the approvals and invariants;
- the events raised.

Rule IDs reference the legacy catalogue ([../audit/LEGACY_BUSINESS_WORKFLOWS.md](../audit/LEGACY_BUSINESS_WORKFLOWS.md)) and the access invariants ([USER_ROLES_AND_PERMISSIONS.md](USER_ROLES_AND_PERMISSIONS.md)). **New** marks rules that did not exist in the legacy.

## 1. End-to-end lifecycle

```mermaid
flowchart LR
  L[Lead] --> O[Opportunity]
  O --> P[Proposal]
  P --> A[Agreement]
  A --> C[Client onboarded]
  C --> PR[Project / Retainer period]
  PR --> T[Tasks & Deliverables]
  T --> RA[Resource allocation]
  RA --> TS[Timesheets]
  TS --> EX[Expenses]
  EX --> INV[Invoices]
  INV --> PAY[Payments]
  PAY --> PROF[Profitability]
  PROF --> REP[Client reporting]
  REP -. renewal / upsell .-> O
  O -. tentative demand .-> RA
  A -. change orders .-> A
```

| # | Stage | Primary actors | System behaviour | Approvals and invariants | Events |
| --- | --- | --- | --- | --- | --- |
| 1 | **Lead** | Sales Rep | Capture from form, import or manual entry; duplicate check; qualification and score | L-1, L-2 | — |
| 2 | **Opportunity** | Sales Rep / Manager | Conversion reuses the existing company and contact (L-3). Stages and probability. **Tentative demand by role is derived from the selected services' effort templates (New)** | L-3, L-4 (close needs confirmation; Lost needs a reason) | `LeadConverted`, `OpportunityStageChanged` |
| 3 | **Proposal** | Sales Rep → Sales Manager → Client | Lines from the catalogue and rate card; versions; tax by legal entity. **Capacity check: shows whether the team can deliver on the proposed dates, using confirmed plus tentative bookings (New, D1).** Shows margin estimate to roles with `COST` | Discount above threshold: approval by someone else (L-7, SOD-1). Edit only Draft or Returned (L-6). Client accepts in the portal (L-8) | `ProposalApproved`, `ProposalAcceptedByClient` |
| 4 | **Agreement** | Sales Manager / Finance Manager / Owner | Generated from the accepted proposal: type (fixed, time & materials, retainer), billing schedule, allowance, payment terms, legal entity, currency. Optional e-signature (R2) | Approval (L-10); terms immutable once approved; amendments only via change order (SOD-5) | `AgreementApproved` |
| 5 | **Client onboarded** | Account Manager | Company lifecycle becomes Client. Portal space created; client users invited; channel connections requested (results) | Client users limited to their company (SOD-8) | `ClientActivated` |
| 6 | **Project / Retainer period** | PM / Account Manager | Project from template (phases, tasks, deliverables, budget by role). Retainer periods generated per billing cycle with allowance | A billable project requires an approved agreement for the same client (L-11) | `ProjectCreated`, `RetainerPeriodOpened` |
| 7 | **Tasks and deliverables** | PM / Team Lead / Team Member | Team-first assignment; dependencies; department workflow fields; internal review, then client approval via the portal | D-1…D-7; client approval bound to an exact version (New) | `TaskAssigned`, `DeliverableSubmitted`, `ClientApprovalDecided` |
| 8 | **Resource allocation** | Operations Manager / PM | Bookings per person or role per week; capacity net of approved leave and holidays; confirmed vs tentative kept separate; skill match | Leave affects capacity only, never performance (legacy planner) | `BookingChanged` |
| 9 | **Timesheets** | Team Member → Team Lead / PM | Daily entries (timer, manual, AI pre-fill from the calendar); weekly submit; approval locks entries; reminders | D-8; SOD-1; reopening is audited (New) | `TimesheetSubmitted`, `TimesheetApproved` |
| 10 | **Expenses** | Team Member → approver → Finance | Receipt capture with AI extraction; project link; rebillable flag | SOD-1; policy limits; a rebillable expense is billed once (New) | `ExpenseApproved` |
| 11 | **Invoices** | Finance | Invoice run proposes drafts from: billing schedule (fixed or milestone), retainer periods (fee + overage), approved time (time & materials), rebillable expenses, applied change orders. Tax per line. E-invoice submission via provider | L-13; issued means immutable (SOD-5); credit note for corrections; issue threshold approval (tenant setting) | `InvoiceIssued`, `EInvoiceAccepted` / `EInvoiceRejected` |
| 12 | **Payments** | Finance / Client (portal view) | Record receipt, allocate to invoices, keep unallocated credit; overdue reminders; payment links (R3, provider) | L-14 | `PaymentAllocated`, `InvoiceOverdue` |
| 13 | **Profitability** | Owner / Executive / Ops / PM / AM (`COST`) | Margin per client, agreement, project and service: recognized fee revenue minus (approved time × role cost rate + direct costs). Excludes media spend (L-16). Shows "unavailable" when inputs are missing (L-15) | Read-only; role-rate costing never exposes individual pay | `BudgetThresholdCrossed` |
| 14 | **Client reporting** | Account Manager → Client | Results from channel metrics vs goals, plus work delivered plus next steps. AI drafts the narrative; a human publishes to the portal | Every number traceable; AI cannot publish (SOD-6) | `ClientReportPublished` |

## 2. Supporting workflows

### 2.1 Retainer cycle (monthly)

```mermaid
sequenceDiagram
  participant AM as Account Manager
  participant SYS as Northstar
  participant FIN as Finance
  participant CL as Client
  SYS->>SYS: Open period (allowance by service)
  loop During month
    SYS->>SYS: Consume allowance from approved time / approved deliverables
    SYS-->>AM: Alert at 80% and 100% (RetainerAllowanceThresholdCrossed)
    AM->>CL: Propose change order (optional, AI may draft)
    CL->>SYS: Approve in portal
  end
  SYS->>FIN: Close period → fee + approved overage → draft invoice
  FIN->>SYS: Review & issue (e-invoice)
  SYS->>SYS: Apply rollover rule to next period
```

Rules:

- **Overage is never billed without either the agreement's overage terms or an approved change order.** (New)
- **Rollover follows the agreement**: none, capped, or full. (New)

### 2.2 Change order (scope creep)

1. The trigger is one of the following:
   - a client request in the portal;
   - an Account Manager or PM finding;
   - an automation detecting work outside the contracted scope lines or beyond the allowance (D2, R3).
2. The system drafts a change order with the scope delta (services and quantities) and the price delta, from the rate card.
3. Internal approval follows the discount and threshold rules, then the client approves in the portal.
4. Applying it creates a new agreement version, updates the budget, allowance and billing schedule, and keeps the history (SOD-5).

### 2.3 Leave → capacity

1. The employee requests leave. The policy (type, unit, balance, part-days) is validated, and overlap is rejected.
2. The approval chain from tenant policy runs; no self-approval (A-7, A-8, SOD-1).
3. Final approval posts a usage entry to the balance ledger and raises `LeaveApproved`.
4. Resourcing reduces capacity. Projects with affected bookings get a conflict alert.
5. Cancelling approved leave reverses the ledger entry and restores capacity. This fixes the legacy gap, where approved leave could not be cancelled.

### 2.4 Evaluation cycle (preserves the original specification)

```mermaid
stateDiagram-v2
  [*] --> Draft: cycle opened (HR)
  Draft --> Submitted: assigned leader writes (E-1, SOD-4)
  Submitted --> Returned: approver returns with reason
  Returned --> Submitted
  Submitted --> Approved: independent approver
  Approved --> Published: HR publishes (factors locked, E-7)
  Published --> UnderAppeal: employee appeals within window
  UnderAppeal --> Published: appeal upheld
  UnderAppeal --> Reevaluation: independent reviewer orders reevaluation
  Reevaluation --> Draft: new version (original preserved, E-6)
```

AI may summarize evidence and readiness. It never scores, approves, publishes or decides appeals (E-8, SOD-6).

### 2.5 Tenant onboarding (time-to-value)

1. Sign-up. Choose a language, the country of each legal entity, the currency and the timezone.
2. Choose a template pack: "Social and performance agency", "Creative and production studio" or "Full-service". The packs come from the legacy's role KPIs, delivery workflows, services and project templates.
3. Import:
   - people, clients and contacts (CSV, or from the legacy Northstar);
   - active agreements and opening balances;
   - an optional HubSpot or Pipedrive sync.
4. Invite users, map them to role templates, and set up approvers.
5. Connect integrations: Google or Microsoft, accounting, e-invoicing provider, ad accounts.
6. Activation checklist: first approved timesheet week, first invoice from an agreement, first portal approval.

### 2.6 Month-end

1. Timesheet compliance check, with reminders and escalation.
2. Lock the period once all timesheets are approved. Late changes go through reopening, with a reason.
3. Invoice run (retainer, time & materials, milestones, rebillable expenses), then review and issue (e-invoice).
4. Accounting sync of invoices, credit notes and payments.
5. Profitability snapshot per client and service, saved for trend comparison.
6. Client reports drafted, reviewed and published.

### 2.7 AI proposal flow (all AI actions)

User asks or an automation triggers → the AI reads through scoped tools (user permissions) → it proposes an action (dry run with a validation result) → the user confirms within the time-to-live → the system executes through the normal command with that user's rights → audit and tool-call log.

This flow is carried over from the legacy implementation and generalized (SOD-6).

## 3. Workflow ownership and SLAs (defaults, tenant-configurable)

| Workflow | Owner | Default SLA / reminder |
| --- | --- | --- |
| Proposal approval | Sales Manager | 1 business day |
| Agreement approval | Owner / Finance Manager | 2 business days |
| Timesheet submission | Team Member | Weekly by the first workday, 12:00 |
| Timesheet approval | Team Lead / PM | 2 business days |
| Leave approval | Per chain | 2 business days; escalate to the next approver |
| Client approval | Client approver | Per request due date; reminder 24 h before |
| Invoice issue after period close | Finance | 3 business days |
| Evaluation appeal decision | Independent reviewer | 7 days (configurable) |
