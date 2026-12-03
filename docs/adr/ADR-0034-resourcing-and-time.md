# ADR-0034: The resourcing context: time entries, weekly timesheets and their approval

- **Status:** Accepted (4 Dec 2026, with slice S1.6a, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** D-8, N-3, SOD-1. N-11 (tentative demand kept apart) comes with bookings in S1.6b.
- **Context documents:**
  - DOMAIN_MODEL §3.7 (Resourcing & Time);
  - USER_ROLES §6 (time: own entry O, approve O / T / D / P / C / A);
  - SCREEN_SPECIFICATIONS S-41 and S-42;
  - FRONTEND_COMPONENT_SPECIFICATION §2.10;
  - ADR-0032 (approvals engine), ADR-0033 (delivery).

## Context

Time is recorded on delivery's tasks, follows people's working calendar, is priced from commercial's rate cards, and is approved on the shared engine. Billing (S1.7) will invoice approved time and materials, so recorded time must keep the rates of its day.

## Decision

1. **A `resourcing` context** downstream of delivery, people and commercial, with the usual layers and five import contracts:
   - the domain is pure Python;
   - the API never reaches persistence;
   - other contexts, delivery included, are reached only through their public application modules;
   - no upstream context depends on resourcing.

   Delivery gained a public `facts` module for this. It answers:
   - a task's assignee, project, manager, client and job role;
   - which tasks a person may see;
   - which projects a person manages, or serves as account manager.
2. **Entries are on tasks, for the task's assignee (D-8):**
   - **Who logs:** the assignee, or the project's manager. Anyone else who can see the task gets a 422 (`not_assignee`, rule D-8). Anyone who cannot see it gets a 404.
   - **Shape:** one entry per person, task and day. An entry is more than zero minutes and at most 24 hours (also a database check).
   - **Day limit:** a person's entries on one day total at most 24 hours. This is checked while the person's week row is locked, so two concurrent saves cannot both pass.
   - **The API sets a day's minutes** (0 removes the entry). With `add`, it adds to them; the task page's "Log time" and the timer use this. With `own`, it acts only on the caller's own time; the week grid and the timer use this.
   - **Corrections:** after a task is reassigned or cancelled, whoever logged time on it may lower or remove that time, never add to it.
   - **Answer:** the person's week, or only the task logged on when the caller may not read that week.
3. **One timesheet per person and week (N-3):**
   - **When it starts:** the week begins on the first working day of the work-week policy in force (Sunday in Egypt). It is created when the first entry is saved, or when an empty week is submitted.
   - **Editable** while open or sent back. **Read-only** once submitted (the owner may recall it until it is decided). **Locked** once approved.
   - **Reopening** an approved week takes an approver over it and a reason. The reason is kept on the week and in the audit log.
4. **Approval is an engine request** (`timesheet`):
   - The default chain is `permission:time:approve`, decided by anyone whose `time:approve` scope covers the week:
     - **T and D:** leaders above the person;
     - **P:** managers of a project with time in the week;
     - **C:** account managers of such a project's client;
     - **A:** organization-wide approvers.
   - The owner is never eligible (SOD-1, plus a database check that a week is never decided by its owner).
   - Sending a week back needs a comment.
5. **Rate snapshot:** each entry keeps the task's job role and two rates, so later price or cost changes never alter recorded time.
   - **Cost:** the role's standard hourly cost in EGP (class `COST`).
   - **Sell:** for billable work only, the role's price on the client's rate card, else the organization's, in the agreement's currency.
6. **Billable:** work on a billable project is billable by default and may be marked non-billable; internal work is never billable.
7. **"Today" accepts the latest date anywhere (UTC+14):** a person whose time zone is ahead of the server can always log today's time. The organization's own time zone can replace this later.

## Consequences

- Actual hours of a task are computed from entries (`GET /time/tasks/{id}`); delivery does not store them, so nothing can drift.
- The P scope for timesheets means "managed projects" only. A project member who manages other projects does not see colleagues' weeks on a project they merely belong to.
- Billing (S1.7) can invoice approved time from its snapshot, without recomputing prices.
- Bookings and the resource scheduler (S1.6b) join this context. They will read capacity from people (`capacity_of`), the same source the timesheet shows.
