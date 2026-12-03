# ADR-0032: One approvals engine for every context

- **Status:** Accepted (3 Dec 2026). The user chose policy-defined chains with rule steps, and moving the S1.4 commercial approvals onto the engine now *(user decisions)*.
- **Rules:** A-7 (the chain comes from versioned policy), A-8 (sequential stages), SOD-1 (no self-approval, with a database backstop).
- **Context documents:** DOMAIN_MODEL ("Approvals: generic approval chains … SOD-1 is checked centrally"), BACKEND_ARCHITECTURE §2.

## Context

Leave (S1.2), discounts, agreements and change orders (S1.4), and later timesheets, expenses, deliverable reviews and development plans all need approvals. Before this ADR each context checked its own approvers and SOD-1, so the rules, the inbox and the audit trail would have diverged.

## Decision

1. **A shared `approvals` context.** It depends on no subject context; an import contract enforces this. Subjects plug in through a registry:
   - A **subject adapter** per request type declares:
     - the allowed decisions and which need a comment;
     - the default chain;
     - how to read the subject's current version;
     - who may decide a record for `permission:` rules;
     - what to do with the final outcome.
   - **Relations** that belong to other contexts are registered by their owner: `manager` (people).
2. **Chains are effective-dated policies** (`ApprovalPolicy`: request type, start moment, steps, fallback). A chain in force never changes: a new version starts later. A request **snapshots** the chain it started with.
3. **Steps** hold one or more **rules**, tried in order:
   - `manager`;
   - `team_lead`: the requester's unit leaders, or the next unit up for a leader;
   - `department_head`;
   - `role:<key>`;
   - `person:<id>`;
   - `permission:<perm>`: anyone with that permission over the subject, evaluated live.

   A step may carry **conditions** on request attributes (for example `days > 5`) and an **SLA**. When no rule finds anyone, the chain's **fallback** applies (default: the Owner). With nobody at all the request is refused (`approvals.no_approver`).
4. **Approvers are resolved when a step becomes pending** and stored on the step, so the inbox is a query, not a computation per person. Permission steps stay live.
5. **SOD-1, three times:**
   - the requester and any excluded people (authors, creators) are never eligible;
   - the engine refuses them with `policy.sod_violation`;
   - a database check constraint (`decided_by <> requester`) refuses a self-decided step even if the code were bypassed.
6. **Decisions are bound to a version.** A request records the subject's version. If the subject changed, the decision is refused (`conflict.version_mismatch`) and needs a new request. Resubmitting cancels the earlier pending request; a partial unique index allows one pending request per subject.
7. **Visibility:** a request is visible only to its participants (requester, approvers, deciders, anyone eligible now); everyone else gets 404.
8. **Notifications** through the outbox: a pending step notifies its approvers, an overdue step reminds them, and the final decision notifies the requester. Summaries are stored in English and Arabic.

## Consequences

- One inbox (`/approvals`) for every request type.
- S1.4's review endpoints still work; they now decide through the engine. Pending items were carried over by a data migration.
- New contexts add approvals by registering an adapter and a default chain.
- **Not yet:**
  - generic out-of-office delegation, beyond the org leadership delegation the `team_lead` and `department_head` rules already follow;
  - scheduled SLA reminders: `remind_overdue` exists, and the platform has no scheduler yet;
  - parallel steps ("any two of").
