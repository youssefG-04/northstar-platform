# Product vision — Phase Three (Gate 3)

Inputs:

- Gate 1 audit: [../audit/](../audit/).
- Gate 2 research and strategy: [../research/](../research/).

Gate 2 decisions carried forward:

- The differentiation pillars and their ranking.
- The beachhead hypothesis: MENA agencies, Egypt first.
- **HR-lite** scope by default.
- The validation plan.

Statements marked *Hypothesis* await that validation.

## Vision

Every agency knows, at any moment, whether the work it sells, delivers and reports is making money and making clients succeed.

## Mission

Give digital, creative and marketing agencies one bilingual operating system. It connects what they sell, what their people deliver, what it costs, and what results clients get, and it automates the busywork while people stay in control of the decisions.

## Product name

**Northstar** (working name, kept from the legacy). Trademark clearance is a Phase Eleven pre-launch task.

## Positioning statement

> For digital, creative and marketing agencies of 10–150 people that sell retainers and projects, Northstar is the agency operating system that connects sales, delivery, profitability and client results in one place. Unlike agency PSA tools, it puts client results next to margin. Unlike work-management tools, it runs agency finances correctly. Unlike ERPs, it is agency-native and live in weeks. It is bilingual Arabic/English by design.

## Target segments

| Segment | Definition | Status |
| --- | --- | --- |
| **Beachhead** | Digital, social, performance and creative agencies in Egypt with 10–150 staff, selling monthly retainers plus projects, invoicing in EGP (and USD for export clients) | *Hypothesis* |
| **Expansion 1** | Same profile in KSA and UAE (SAR/AED, ZATCA) | *Hypothesis* |
| **Expansion 2** | English-speaking SMB agencies worldwide | *Hypothesis* |
| **Excluded for now** | Holding groups and enterprise networks, freelancers under 5 people, in-house marketing departments | — |

## Ideal customer profile (initial)

| Attribute | Value |
| --- | --- |
| Headcount | 15–80 employees, at least 2 departments (e.g. creative + media) |
| Revenue model | At least 40% of revenue from monthly retainers; the rest from projects or campaigns |
| Clients | 10–60 active clients |
| Current stack | A spreadsheet or general PM tool (ClickUp, monday, Asana, Trello) + accounting software + manual client reports (slides or Looker Studio) |
| Trigger events | A margin surprise; key-person dependency in finance or operations; scaling past ~25 staff; the e-invoicing mandate; a client churn after "we couldn't show results" |
| Buyer / champion | Founder or managing director (buyer); operations manager or head of client services (champion) |

## Core pain points (to be validated in interviews)

1. **Margin blindness.** Profitability per client or retainer is known only after month-end, if at all.
2. **Overselling and over-servicing.** Sales commits work without capacity, and retainers drift beyond their scope unbilled.
3. **Proving value.** Client reports are assembled by hand from ad platforms. They are disconnected from what the team actually did.
4. **Tool sprawl and re-keying.** CRM, PM, time, invoices and reports are separate, so the same data is typed three times.
5. **Approvals by WhatsApp and email.** Client approvals of creative work are scattered; there is no audit trail.
6. **Language and compliance.** Teams and clients work in Arabic, but tools are English-only. Invoices must meet local e-invoicing rules.
7. **People blind spots.** Workload is unfair and invisible, and leave surprises projects. Evaluations are subjective and undocumented.

## Value proposition

| For | We provide | Outcome |
| --- | --- | --- |
| Agency owner | One client view of revenue, cost, margin and results; capacity-aware pipeline | Protect margin; sell what the team can deliver |
| Operations | Resource scheduling, timesheets, budget-burn alerts, leave as capacity | Fewer fire drills; fair workload |
| Account manager | Retainer allowance tracking, change orders, client portal, AI-drafted client reports | Less admin; stronger renewals |
| Finance | Contract-driven invoicing with tax and e-invoicing, receipts allocation, accounting sync | Faster billing; compliant invoices; fewer errors |
| Team member | Clear priorities, simple time entry, transparent evaluation | Less chasing; fair recognition |
| Client | One branded portal for approvals, results, invoices and requests | Transparency; faster approvals |

## Differentiation (from Gate 2, ranked)

1. **Client results and profitability together.** Campaign results and delivery cost appear in one client view.
2. **Selling and delivery stay aligned.** The system warns when sold work exceeds the team's capacity, tracks retainer allowances, and flags work outside the agreed scope.
3. **Arabic first, ready for MENA compliance.** Full right-to-left support, plus Egypt (ETA) and Saudi (ZATCA) e-invoicing through an accredited provider.
4. **People-aware operations with governed AI.** Skills, fair workload, leave and evaluations, with AI that proposes and people who approve.
5. **A complete client portal** included in every plan.

## Product principles

1. **Correct before clever.**
   - Approved financial terms are immutable.
   - Corrections create new records (credit notes, change orders, new versions).
   - Missing evidence shows as "unavailable", never as an invented number.

   These rules are inherited from the legacy rules L-1…L-16.
2. **People decide; the system proposes.** AI and automations never approve money, scores, hiring, firing or payroll.
3. **Least privilege by default.** Every record is scoped. Sensitive fields (compensation, personal, performance) are a separate permission. No self-approval.
4. **Tenant isolation is non-negotiable.** No cross-tenant reads, even in analytics or AI.
5. **Bilingual parity.** Every user-facing and client-facing surface ships in Arabic and English, with RTL.
6. **Integrate before rebuilding.** Accounting, payroll, ad-data connectors, email and calendar are integrations, not rewrites.
7. **Fast to value.** An agency can go live with templates in under two weeks (target).

## Non-goals (initial releases)

- A general ledger.
- Payroll calculation and statutory HR (payroll export only).
- A full recruitment ATS.
- A generic docs, wiki or chat suite.
- Our own catalogue of hundreds of ad-platform connectors.
- Enterprise holding-group consolidation.
- Native mobile apps (responsive web and PWA first).

## Legacy features outside the default scope (Gate 3 decision)

These legacy capabilities are **not** in the HR-lite scope unless Gate 3 says otherwise:

- Payroll calculation.
- Recruitment pipeline beyond "hire → create employee".
- Confidential complaints.
- Engagement surveys.
- Termination workflow.

**Recommendation:** keep their designs in the rule catalogue, and revisit them after R3, based on customer demand.

## Success metrics

| Level | Metric | Target (initial; revisit after pilots) |
| --- | --- | --- |
| North star | **Agencies with weekly-reviewed client margin.** Share of active tenants whose operations or owner role opens the client profitability view at least once a week | ≥ 60% of paying tenants by month 6 after launch |
| Activation | Tenant reaches "first invoice issued from a contract" **and** "first approved timesheet week" | Within 14 days of signup |
| Engagement | Weekly active users / licensed users | ≥ 70% |
| Value | Self-reported or measured reduction in unbilled hours (change orders and retainer overage billed) | +5% billed hours vs baseline (pilot measurement) |
| Retention | Logo churn | < 2% per month |
| Quality | Severity-1 incidents (data leak, wrong invoice) | 0 |
