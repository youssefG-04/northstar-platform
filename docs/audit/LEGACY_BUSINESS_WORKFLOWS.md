# Legacy business workflows

Each workflow lists:

- its actors;
- its states;
- the **business rules enforced by code** (with source);
- its status, and the tests that cover it.

Every rule listed was **Verified** in source, and the tests named were executed in this audit, all passing. These rules are the knowledge most at risk in a rebuild. Each rule ID (e.g. `L-3`) should become an acceptance test in the new system.

---

## 1. Lead-to-cash (the agency lifecycle)

```
Lead ─convert─▶ Company + Contact + Deal ─stages─▶ Won ─convert─▶ Draft client contract ─approve─▶ Approved contract
                                   └─ Quotation (versions, approval, client acceptance) ─convert─┘                │
                                                                                                                  ▼
                       Payments ◀─allocate─ Invoices (issued) ◀───────────── Project (+milestones from template) ─▶ Members ─▶ Tasks ─▶ Time / Deliverables
```

| ID | Rule | Source |
| --- | --- | --- |
| L-1 | A new lead with the same email or phone as an existing lead is rejected | business.py (legacy repo HR-PLatform `backend/business.py`) `validate_values` |
| L-2 | Lead and deal owners must belong to the selected sales team, and to the actor's sales scope unless the actor is owner or executive | same |
| L-3 | Lead conversion requires explicit confirmation. It reuses an existing company with the same name (case and whitespace ignored) and an existing contact with the same email. It moves the lead's activities onto the account and deal. A lead converts only once | `convert_lead` |
| L-4 | Changing a deal into a Won or Lost stage requires `confirmed: true`. Lost requires a reason. The probability follows the stage, and `actual_close` is stamped | `validate_values` |
| L-5 | A converted deal's client, stage, value and currency are frozen | same |
| L-6 | A quotation is edited only in Draft or Returned. Otherwise a new version is created, linked to the parent | `update`, `quotation_action` |
| L-7 | Approving, rejecting or returning a quotation needs the sales_manager or owner role, confirmation and a comment | `quotation_action` |
| L-8 | A quotation becomes a contract only when Approved internally **and** Accepted by the client, and only once | same |
| L-9 | Only a Won deal converts to a contract, once. The account becomes "Active client" | `convert_deal` |
| L-10 | Contract approval needs the owner or sales_manager role and confirmation. An approved contract's financial terms and dates are frozen, and it cannot return to Draft | `validate_values` |
| L-11 | A project requires an approved contract for the same client, and the contract's deal must be Won | same |
| L-12 | A project closes only when every task, deliverable and milestone is complete | same |
| L-13 | An invoice requires an approved contract, a positive amount and due ≥ issue date. Issued invoices are frozen. Issued cannot revert to Draft, and Cancelled is final. An invoice with receipts cannot be cancelled | same |
| L-14 | A receipt reference must be unique per contract. Receipts allocated to an invoice must belong to the same contract, the invoice must be Issued, and receipts cannot exceed the invoice balance | same |
| L-15 | Revenue from a contract shared by several projects is **not** allocated. Profit is shown as unavailable rather than invented | `analytics` |
| L-16 | Client advertising spend is kept separate from agency fees and costs | `analytics`, `campaigns` |

Coverage: `test_platform`, `test_audit`, `test_extended`; `z-projects-campaigns.spec.js`.
Status: **Functional.**

Gaps:

- No tax.
- No invoice lines.
- No retainers or recurring billing.
- No billable time to invoice.
- No client-side acceptance (the client's status is recorded by staff).

## 2. Delivery

| ID | Rule | Source |
| --- | --- | --- |
| D-1 | Task assignment is team-first. Within one's own team, assign authorized members. Another team can receive a task only through its leader. Project tasks also require the assignee to be a project member | `task_assignees`, `validate_task` |
| D-2 | A task with deliverables cannot be moved to another assignee or project | `validate_task` |
| D-3 | Planning fields (assignee, team, project, complexity, title, due, priority, estimate, required skills) change only by the responsible supervisor or project manager | people_policy.py (legacy repo HR-PLatform `backend/people_policy.py`) `before_update` |
| D-4 | A task cannot be closed while it has open dependencies. Dependencies must share a project or an internal team. Cycles are rejected | `before_update`; `/tasks/{id}/dependencies` |
| D-5 | Task quality and approval must come from a different person: the assigned leader or the project manager | `before_update` |
| D-6 | A deliverable is reviewed by the owner, the project manager or the contributor's leader, never by the contributor. A comment is required. Revision Required increments the version and revision count, and the status is mirrored to the task | `review_deliverable` |
| D-7 | Deliverable content must complete the department workflow's required fields | `validate_values` |
| D-8 | Time is logged only for the task assignee, by them or their project manager. Hours must be greater than 0, and at most 24 per person per day in total. The task's actual hours are recomputed | same |
| D-9 | Only the assigned project manager or owner administers members, milestones, risks and campaigns. A risk owner must be a member | same |
| D-10 | An active campaign past its end date needs an extension reason | same |

Coverage: `test_work_access`, `test_platform`; `workflows.spec.js`.
Status: **Functional.**

Gaps:

- No scheduling calendar.
- No timesheet approval or billable rates.
- No unassigned backlog (`tasks.employee_id NOT NULL`).

## 3. Leave and attendance

| ID | Rule | Source |
| --- | --- | --- |
| A-1 | Check-in/out once per day. Not on approved full-day leave or company holidays. The owner and admin accounts do not take part | service.py (legacy repo HR-PLatform `backend/service.py`) `attendance_action` |
| A-2 | Classification: after 09:15 is Late; after 11:00 is Absent (pending HR review); otherwise Normal. **These times are hard-coded** | `classify_attendance` (legacy repo HR-PLatform `backend/service.py:453-462`) |
| A-3 | Optional geofence: Haversine distance check. Cannot be enabled at (0,0) or without explicit confirmation | `attendance_action`, `save_settings` |
| A-4 | A missing punch on a past scheduled day is shown as an absence indicator only, never deducted automatically | insights.py (legacy repo HR-PLatform `backend/insights.py`) `attendance_report` |
| A-5 | Only HR reviews absences (Excused or Unauthorized), with a reason, within 30 days, and not on leave or holidays | `review_attendance` |
| A-6 | HR corrections stay within the same day. The before and after values are kept. CSV import is all-or-nothing, with duplicate and pre-employment checks | `correct_attendance`, `import_attendance` |
| A-7 | Leave: the date range lies within one calendar year. Units equal calendar days or workdays (by policy). No overlap with pending or approved leave. The approver chain comes from settings (leader, manager, hr, owner), with fallback to HR or owner | `prepare_leave`, `approval_chain` |
| A-8 | No one approves their own leave. Stages are sequential. The final approval deducts balance atomically (rejected if insufficient) and marks attendance Excused. Rejection skips the remaining stages | `decide_leave` |
| A-9 | Nothing touching a finalized (approved) payroll month can change | `require_open_payroll_period` |

Coverage: `test_services`, `test_audit`, `test_extended`.
Status: **Functional**, but A-2 is not configurable (it contradicts the Settings screen).

## 4. Payroll

| ID | Rule | Source |
| --- | --- | --- |
| P-1 | HR only. "Process" prepares a draft for each active, onboarding or notice employee, excluding owner and admin, and skips approved months | `payroll_action` |
| P-2 | Hourly rate = monthly salary ÷ working days ÷ (end − start hours). Overtime = minutes × rate × multiplier | `simulate_payroll` |
| P-3 | Late arrivals are recorded but **never deducted** (fixed policy) | same; `save_settings` |
| P-4 | Each reviewed unauthorized absence deducts **4 days'** salary (fixed policy) | same |
| P-5 | Unpaid leave is deducted pro rata by `payroll_factor` and by the share of days in the month | same |
| P-6 | Approval is blocked while the month has unresolved absences or pending leave. It recalculates at approval time, then freezes the result as an immutable snapshot, records an audit entry and notifies the employee | `payroll_action` |
| P-7 | Deductions above gross pay are rejected | `simulate_payroll` |

Coverage: `test_services`, `test_audit`.
Status: **Functional as a calculator.** Not a payroll engine: no tax, social insurance, bank file or legal compliance.

## 5. Performance and evaluation

| ID | Rule | Source |
| --- | --- | --- |
| E-1 | Only the assigned team leader creates or edits an employee's KPIs and learning plans. A leader never manages their own line manager, the team manager, or any senior, HR or admin account | `assigned_leader` |
| E-2 | The employee can only set "Review requested" on their own KPI. They never enter their own results | `before_update` |
| E-3 | A target or weight change of at least the threshold (default 20%) requires a justification and confirmation | same |
| E-4 | Evaluation: draft → submitted, which snapshots the factors and the weighted score (Σ min(1, achievement) × weight ÷ Σ weight × 100) | evaluations.py (legacy repo HR-PLatform `backend/evaluations.py`) |
| E-5 | An independent manager approves or returns the evaluation, then publishes it. Employees see only published results | `review_evaluation`, `publish_evaluation` |
| E-6 | Appeals are allowed within the configured window (14 days) and go to an independent reviewer. The reviewer either upholds the evaluation or orders a reevaluation, which becomes a new version; the original is preserved | `appeal_evaluation`, `decide_appeal` |
| E-7 | KPI factors are locked while an evaluation is in review, published or under appeal | `frozen` |
| E-8 | AI never scores, publishes or decides appeals (these tools do not exist) | `ai_tools.FORBIDDEN_TOOLS` |

Coverage: `test_intelligence`, `test_platform`.
Status: **Functional.**

## 6. People lifecycle

- **Hire.** HR moves a candidate into an employee with a position, an onboarding checklist and a leave balance, and decrements the vacancy's openings (`hire_candidate`). Setting the stage to "Hired" directly is blocked.
- **Onboarding.** Checklist items are visible for 3 months after joining; HR can grant exceptions.
- **Resignation.** The notice period comes from the contract or settings. HR acknowledges, which sets the employee to Notice and creates an offboarding checklist. Completion requires every checklist item, an exit interview and a reviewed settlement. It archives the employee and revokes their sessions.
- **Termination.** The owner initiates, with a document, reason and dates. HR adds HR and legal assessments. The owner approves with confirmation. HR completes it after the checklist, settlement and access closure. A rejection needs a reason.

Status: **Functional.**

## 7. Employee voice

- **Cases.** Anonymous cases store no employee ID. Follow-up uses a one-time token, saved as a browser bookmark. HR handles cases; the owner sees a case only if HR explicitly shares it. Each case has a categorized history.
- **Surveys.** One response per user per survey and per calendar month. Results are hidden below the minimum group size (≥ 3). Raw comments are never returned.

Status: **Functional.** This is a distinctive privacy design and worth keeping.

## 8. AI-assisted operations (added 24–28 Nov)

- **Agent tools.** Read tools are scoped to the user's permissions. Write tools only *propose*: the change is dry-run in a rolled-back savepoint and stored as a proposal. The same user must confirm it within 24 hours, and it then executes through the normal service functions. Every call is logged; text that looks like prompt injection is flagged.
- **Automations.** Triggered by schedule or by event, with an idempotency key, retries and a loop guard. They produce recommendations and notifications only.
- **Document intake.** Classify → extract → validate (arithmetic, duplicates) → human review and correction → authorized apply, which creates *drafts* only.

Status: **Functional** against a mocked provider; **unverified** against a live model.

## 9. Cross-cutting conventions to preserve

- Destructive or consequential actions require `confirmed: true` plus a reason.
- Audit records hold before/after values with secrets removed.
- Historical financial and evaluation records are never rewritten. A change creates a new version or a new record.
- Missing evidence produces "unavailable", never an invented figure.
