# User journeys

These are target journeys for R1–R3.

- Screen IDs (`S-xx`, portal `P-xx`) refer to [SCREEN_SPECIFICATIONS.md](SCREEN_SPECIFICATIONS.md).
- Personas are from [../product/USER_PERSONAS.md](../product/USER_PERSONAS.md).
- Rule IDs are from the product docs.

Each journey lists:

- the trigger;
- the steps, with screens;
- the system behaviour;
- the edge cases;
- a **measurable success criterion** for usability tests and analytics.

Journeys marked ★ are the critical paths covered by end-to-end tests in both languages.

---

## J1 ★ Agency goes live (tenant onboarding) — P1 Owner, P2 Ops

**Trigger:** sign-up, or a vendor invite.

1. **S-01:** create the account (e-mail and password; no MFA since ADR-0058).
2. **S-02 Onboarding wizard:**
   1. Organization: language, currency, timezone.
   2. First legal entity: country, tax ID, e-invoicing profile.
   3. Template pack (Social and performance / Creative studio / Full-service).
   4. Import people and clients (CSV, or legacy Northstar).
   5. Invite users and map roles.
   6. Connect integrations (calendar, accounting, e-invoicing).

   Every step can be skipped and resumed later.
3. The activation checklist appears on the home screen (S-03): first approved timesheet week, first invoice from an agreement, first client approval.

**Edge cases:**

- Import validation errors show a per-row report, and nothing is imported until the batch is valid (legacy import rule).
- If the e-invoicing provider is not yet connected, invoices cannot be issued, and the system says why.

**Success:** median time to the first invoice issued from an agreement ≤ 14 days (vision activation metric). The wizard is completed in ≤ 30 minutes, excluding the import preparation.

## J2 ★ Lead to signed agreement — P5 Sales rep, P4 Sales manager, P11 Client

1. **S-22 Pipeline:** capture or convert a lead. Duplicate check (L-1, L-3).
2. **S-23 Opportunity:** add services and see the tentative demand by role.
3. **S-24 Proposal builder:**
   - Lines come from the catalogue and rate card, with tax per legal entity.
   - The live totals panel shows the margin estimate to users who hold `COST`.
   - R3: a capacity panel shows whether the team can deliver from the start date.
   - Submit.
4. **S-12 Approvals (manager):** approve the discount above the threshold, with a required comment (L-7, SOD-1).
5. Send to the client, who receives a link.
6. **P-02:** the client accepts the proposal (L-8).
7. **S-25 Agreement:** generated from the accepted proposal. Approve, then activate (L-10).
8. Activation creates the project from the template (J3), retainer periods and the billing schedule. Tentative bookings become confirmed ones.

**Edge cases:**

- Editing a proposal after it is sent creates a new version.
- Lost requires a reason (L-4).
- A client in another currency gets that currency's rate card.

**Success:** a proposal built from the catalogue in ≤ 10 minutes for 5 lines. Zero agreements activated without approval (audit check).

## J3 Project kickoff — P6 PM, P2 Ops

1. **S-31 Project (created at activation):** review phases, tasks and budget by role from the template; adjust.
2. **S-40 Schedule:** book people to roles, seeing capacity net of leave and holidays. Conflicts are highlighted.
3. **S-32 Tasks:** assign within the team (D-1); set dependencies (D-4).
4. Notify the team. Tasks appear in My work (S-08).

**Success:** kickoff of a templated project in ≤ 20 minutes; no booking above 100% capacity without an explicit override.

## J4 Weekly capacity planning — P2 Ops

1. **S-04 Ops home:**
   - utilization by team (heatmap);
   - over- and under-allocated people;
   - tentative demand from the pipeline, kept separate from confirmed work;
   - projects at risk.
2. **S-40 Schedule:** rebalance by moving or splitting bookings (keyboard or drag). AI may propose rebalancing (J14).
3. Message the PMs affected (comments or notifications).

**Success:** the Ops lead completes weekly planning in ≤ 30 minutes, and reports that it is "faster than today" in U-tests.

## J5 ★ A team member's day — P7 (often mobile, Arabic)

1. **S-08 My work:** today's tasks by priority, due dates, and deliverables waiting for review.
2. Update a task's status, attach work, and submit a deliverable for internal review (**S-33**).
3. **S-41 My time:** start a timer, or enter a duration on a task. R2: accept AI-suggested entries from the calendar.
4. End of week: review the grid and **Submit** the timesheet.

**Edge cases:**

- Over 24 h in a day is blocked (D-8).
- Logging time on a task you're not assigned to is blocked, unless you are the PM.
- Offline drafting on the PWA syncs later.

**Success:** a weekly timesheet is submitted in ≤ 3 minutes (U6). Timesheet compliance is at least 90% by the first workday of the next week, at pilot agencies.

## J6 ★ Timesheet and leave approvals — P8 Team lead

1. **S-12 Approvals:** timesheets grouped by team; open one to see the week and any variance against bookings.
2. Approve (batch is allowed after preview), or reject with a reason.
3. Leave requests show their impact on capacity ("removes 16 h from Project X bookings"), then approve.

**Edge cases:** your own items are not actionable (SOD-1); reopening an approved timesheet requires a reason and is audited.

**Success:** median approval time ≤ 2 business days (SLA).

## J7 ★ Client approves a deliverable — P11 Client (mobile, Arabic), P3 AM

1. The AM requests client approval from **S-33**, choosing the version and the approvers.
2. The client receives an email (in their language) and opens **P-02** on a phone.
3. The client views the asset and approves, or requests changes with a comment and an annotation (R2 proofing).
4. The decision is bound to that version. The team is notified, and the task status updates.

**Edge cases:**

- If the asset changes after the request, a new request is required.
- Expired links lead to login.
- A client user sees only their own company's items (SOD-8).

**Success:** at least 70% of approvals completed in the portal, not over email or WhatsApp, at pilot clients. The client completes an approval in ≤ 1 minute on mobile (U5).

## J8 Retainer month and change order — P3 AM, P11 Client, P9 Finance

1. **S-21 Client 360 → Money tab:** the allowance meter per service. An alert at 80% (`RetainerAllowanceThresholdCrossed`).
2. When the client asks for extra work, the AM creates a change order (**S-26**) from the client page. AI may draft it from the request (proposal only).
3. Internal approval → client approval in **P-02**.
4. Applying it updates the agreement version, the budget and the billing.
5. Period close: fee plus approved overage go to a draft invoice (J9).

**Success:** overage billed vs overage delivered ≥ 95% at pilot agencies (value metric: unbilled hours ↓).

## J9 ★ Month-end invoicing with e-invoicing — P9 Finance

1. **S-09 Finance home:**
   - timesheet compliance;
   - unapproved items blocking billing;
   - e-invoice rejections;
   - receivables (AR) ageing.
2. **S-51 Invoice run:**
   1. Choose the legal entity and period.
   2. The system proposes drafts from billing schedules, retainer periods, approved time & materials time and rebillable expenses.
   3. Exceptions are shown first: missing tax code, unapproved time, currency mismatch.
3. Review the drafts and edit the draft lines.
4. **Issue** (typed confirmation above the threshold; SOD where configured).
5. E-invoice status updates live. A rejection opens a correction task (credit note and reissue, per the regime).
6. Send the invoices; the client sees them in **P-03**.
7. **S-53:** record payments and allocate them (L-14).

**Success:** a 30-agreement invoice run reviewed and issued in ≤ 45 minutes. E-invoice first-pass acceptance ≥ 98%.

## J10 Monthly client report — P3 AM (R2)

1. **S-61 Client report editor:**
   1. Pick the client and month.
   2. The template pre-fills results vs goals (from connectors), work delivered (approved deliverables and tasks) and next steps.
   3. "Draft narrative with AI" writes Arabic and/or English, citing sources. Every number is traceable.
2. Edit, preview the bilingual PDF, then send for internal review.
3. **Publish** to the portal (**P-04**). The client is notified.

**Success:** report preparation drops from about 1 day to ≤ 1 hour per client (U-test, then pilot measurement).

## J11 ★ Owner's weekly margin review — P1 Owner

1. **S-03 Owner home** (on Sunday morning):
   - KPI tiles: revenue recognized, margin %, cash collected, receivables overdue, utilization, pipeline (confirmed vs weighted);
   - each tile shows its delta vs last week and month.
2. Clients ranked by margin and trend → open a low-margin client → **S-21 Client 360** to see the cause: over-servicing, unbilled overage or results trend.
3. Act: ask the AM (comment or mention), or approve a change order.

**Success:** the review is completed in ≤ 10 minutes. This is the north-star metric: the weekly margin view is used.

## J12 Leave request → capacity — P7, P8, P2

1. **S-44:** request leave, with dates and part-days and a balance preview (from the ledger).
2. Approval chain (J6).
3. On approval, capacity drops in **S-40**. Affected bookings are flagged to the PM and Ops.
4. Cancelling approved leave reverses the ledger entry and restores capacity.

**Success:** zero projects discover approved leave after the fact. Every conflict is flagged at approval.

## J13 Evaluation cycle with appeal — P10 HR, P8 Lead, P1/Dept head, P7 (R3)

1. HR opens the cycle with templates and weights (**S-45**).
2. The lead writes the evaluation, using evidence: KPIs, delivery and quality (E-1).
3. An independent approver approves or returns it (SOD-4).
4. HR publishes; the factors lock (E-7).
5. The employee views it and may appeal within the window.
6. An independent reviewer upholds it, or orders a reevaluation, which creates a new version and preserves the original.

AI can summarize evidence but never scores or decides (E-8).

**Success:** 100% of published evaluations have an approver different from the writer (audit check).

## J14 AI-assisted rebalancing — P2 / P6 (any user, any page)

1. Open the **AI panel** (S-14) on the Schedule: "Who's overloaded next week? Suggest a rebalance."
2. The answer separates facts (bookings, leave), calculations (utilization), predictions (deadline risk) and recommendations, with source chips.
3. **ProposalCards** (reassign tasks or move bookings) show a dry-run diff → **Confirm** → executed as the user and audited.

**Edge cases:**

- AI disabled for the tenant: the panel explains how to enable it.
- An over-cap usage message.
- A proposal that the policy blocks shows why.

**Success:** 0 AI actions executed without user confirmation (audit). Acceptance rate of proposals is tracked as a quality signal.

## J15 Support access (break-glass) — P12 Operator, P1 Owner

1. The operator requests read-only access, with a reason and a duration of at most 72 h.
2. The Owner gets a notification and approves it in **S-75**, with step-up re-authentication.
3. The access is time-boxed, and every read appears in the tenant's audit log.
4. Revocation is possible at any time.

**Success:** 100% of support reads are attributable and visible to the tenant.

---

## Journey → release map

| Release | Journeys |
| --- | --- |
| R1 | J1, J2 (without the capacity panel), J3, J4, J5, J6, J7 (without annotations), J8, J9 (Egypt ETA), J11, J12, J14, J15 |
| R2 | J7 annotations (proofing), J9 (KSA ZATCA), J10, AI time pre-fill in J5 |
| R3 | J2 capacity panel, J13, AI scope-creep proposals in J8 |
