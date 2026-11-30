# User personas (proto-personas)

These are **proto-personas**. They are built from:

- the legacy app's domain (a Cairo creative agency);
- the Gate 2 research;
- common agency-operations patterns.

They are **hypotheses** until the 15–20 validation interviews (Gate 2 plan, step 1) confirm or revise them. Names are illustrative. Each persona lists the claims to test.

---

## P1 — Karim, Agency Owner / Managing Director (buyer)

- **Context:**
  - Founded a 45-person social and performance agency in Cairo.
  - About 30 retainer clients and some project work.
  - Bills in EGP, plus USD for two Gulf clients.
- **Goals:** grow margin, not just revenue; know which clients are worth keeping; stop surprises at month-end.
- **Frustrations:**
  - Profit per client exists only in a finance spreadsheet, weeks late.
  - Learns about overloaded teams from resignations.
- **Uses:**
  - Weekly client profitability.
  - Pipeline with capacity.
  - Cash collection.
  - Evaluation approvals for department heads.
- **Device:** laptop on Sunday planning; phone for approvals.
- **Language:** reads finance in English; prefers Arabic for people matters.
- **Test:** is a weekly margin review a real habit worth paying for? Is a price above $15 per user acceptable?

## P2 — Nour, Operations Manager (champion)

- **Context:** runs resourcing for creative, media and content teams. Owns the PM tool and timesheet chasing.
- **Goals:** fair workload, on-time delivery, accurate timesheets with little nagging.
- **Frustrations:**
  - Leave and holidays not visible in the plan.
  - Sales promising dates without asking.
  - Three tools to update for one change.
- **Uses:** resource scheduler, capacity forecast (confirmed vs tentative), timesheet approvals, budget-burn alerts, project templates.
- **Test:** does capacity-aware selling (D1) resonate? How much time goes to timesheet chasing today?

## P3 — Salma, Account Manager / Client Services

- **Context:** manages 6 retainer clients. She is the client's day-to-day contact and writes the monthly reports.
- **Goals:** happy clients, renewals, no scope creep.
- **Frustrations:**
  - Clients ask for "small extras" constantly.
  - Building the monthly report takes about a day per client (*Assumption*).
  - Approvals are lost in WhatsApp.
- **Uses:**
  - Retainer allowance view.
  - Change orders.
  - Client portal approvals.
  - AI-drafted client report: results, work delivered and next steps.
- **Test:** report preparation time; willingness to move approvals into a portal; how often scope creep happens.

## P4 — Omar, Sales / New Business Manager

- **Context:** leads 4 sales reps. Builds proposals from past decks and a price list.
- **Goals:** win rate, deal velocity, accurate forecasts.
- **Frustrations:**
  - Proposals priced from memory.
  - Doesn't know the true cost of a service.
  - Handover to delivery is lossy.
- **Uses:**
  - Pipeline.
  - Proposal builder from the service catalogue and rate cards.
  - Approval of discounts.
  - Contract handover that auto-creates the project and budget.
- **Test:** does margin-aware proposal pricing (D6) change behaviour, or is the price set by the market?

## P5 — Hana, Sales Representative

- **Goals:** log activity quickly; send proposals fast; see her own targets.
- **Uses:** leads, deals, activities, proposals (draft), mobile-friendly logging.
- **Constraints:** sees only her own records, plus her team's if granted.

## P6 — Youssef, Project Manager / Producer

- **Context:** runs video and content productions and multi-month campaigns.
- **Goals:** deliver on time and on budget; clean handoffs between departments.
- **Uses:**
  - Projects and phases.
  - Task assignment within the team's capacity.
  - Dependencies.
  - Deliverable reviews (internal, then client).
  - Risk log.
  - Budget burn.

## P7 — Team Members (Designer, Media Buyer, Content Creator, Video Editor, Developer)

- **Goals:** clear priorities, little admin, fair recognition.
- **Frustrations:** timesheets, unclear briefs, revisions without context, opaque evaluations.
- **Uses:**
  - My work (today and this week).
  - Timer or quick time entry, with AI pre-fill from the calendar (B1).
  - Deliverable submission.
  - Leave requests.
  - Own skills and evaluation results.
- **Design note:** these are **job titles, not permission roles**. They share the Team Member role, with skills and positions as attributes.

## P8 — Mona, Team Lead / Department Head

- **Goals:** develop people; balance work; quality output.
- **Uses:**
  - Team workload.
  - Task assignment.
  - Internal deliverable review.
  - KPI setting for assigned members.
  - Evaluations (leader writes; an independent manager approves).
  - Leave approval.

## P9 — Tarek, Finance Manager

- **Context:** a part-time accountant plus Tarek. They use desktop accounting software.
- **Goals:** invoice on time, collect cash, keep compliant, close the month fast.
- **Frustrations:**
  - Invoices typed from contracts by hand.
  - Retainer overages missed.
  - E-invoicing submission handled separately.
- **Uses:**
  - Billing schedule from contracts.
  - Invoice runs (retainer, milestone, time & materials).
  - Tax codes.
  - E-invoice submission status.
  - Receipts allocation.
  - Expense approval.
  - Accounting sync.
  - Profitability reports.

## P10 — Laila, HR / People Manager (HR-lite)

- **Goals:** accurate people records, smooth onboarding, fair and documented evaluations, leave under control.
- **Uses:** employee profiles, positions and skills, leave policies, holiday calendars, evaluation cycles and appeals, development plans, payroll export.
- **Constraint:** sees compensation; is not automatically an agency admin (separation of duties).

## P11 — Client Approver (external)

- **Context:** the brand or marketing manager at the client.
- **Goals:** approve creative quickly, see results, find invoices, request work.
- **Uses:**
  - Portal home: pending approvals, results dashboard, invoices, requests.
  - Can be invited per client account and per project.
- **Constraints:**
  - Never sees internal costs, rates, margins or other clients.
  - Arabic or English per user.

## P12 — Platform Operator (vendor staff, "Super Admin")

- **Goals:** run the service, support tenants, handle billing and incidents.
- **Constraints:**
  - No routine access to tenant data.
  - Support access is time-boxed, granted by the tenant, and audited (break-glass).

---

## Persona → role mapping

| Persona | Default role template (see [USER_ROLES_AND_PERMISSIONS.md](USER_ROLES_AND_PERMISSIONS.md)) |
| --- | --- |
| P1 | Organization Owner and/or Agency Executive |
| P2 | Operations Manager |
| P3 | Account Manager |
| P4 | Sales Manager |
| P5 | Sales Representative |
| P6 | Project Manager |
| P7 | Team Member |
| P8 | Team Lead or Department Head |
| P9 | Finance Manager |
| P10 | HR Manager |
| P11 | Client User |
| P12 | Platform Operator (outside the tenant) |
