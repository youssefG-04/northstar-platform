# ADR-0046: Built-in automations

- **Status:** Accepted (10 Dec 2026, with slice S1.11 part 4, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** FR-AUT-01 ("idempotent; recommendations or notifications only"), FR-ANA-02, FR-COM-05 (renewal reminders); screen S-74 (settings).
- **Context documents:**
  - ADR-0007 (outbox and event consumers);
  - ADR-0041 (analytics read models), which left renewal reminders to this slice;
  - BACKEND_ARCHITECTURE §9 (notifications) and the daily scheduler (`kernel/schedule.py`, S1.10);
  - the legacy engine (`backend/automation.py` in HR-PLatform), whose rules were read as a reference, not ported.

## Decision

1. **Six automations, built in, on by default.**

   | Automation | Watches | Who hears it | How often |
   | --- | --- | --- | --- |
   | Deadline risk | Projects in planning or under way: late open tasks, late milestones, open high risks, a due date passed with work open | The project manager | Weekly while medium or high, and again in the week it rises to high |
   | Timesheet reminders | Last week's timesheet of each person expected to work that week (capacity above zero), not handed in | The person | Once a week |
   | Budget and retainer thresholds | A project budget or retainer allowance reaching 80% and 100% (announced by analytics, FR-ANA-02) | The project manager, or the client's account manager | Once per threshold |
   | Overdue invoices | Issued invoices still owed 1, 15, 30, 60 and 90 days after their due date | The issuer and the client's account manager; holders of `finance.payments:read` when neither is an active staff member | Once per stage |
   | Renewal reminders | Active agreements whose end date falls within their notice period | The agreement's owner and the client's account manager | Once per end date |
   | Stale deals | Open deals past their expected close date, or untouched for 14 days (no change, no activity logged or done) | The deal's owner | Once per close date passed, once per quiet spell |

2. **They only notify.** A notification in the app and an e-mail in the person's language; no record is changed and no proposal is made. The messages say so where it matters ("nothing is recorded automatically").
3. **Deadline risk is counted, not forecast.** Points: 10 per late task (at most 40), 30 when the project's own due date passed with work open, 8 per late milestone, 8 per open high risk. 40 or more is high, 15 to 39 medium, less says nothing. The message lists the counts, so the manager sees why.
4. **Once per subject and period, by construction.** Each message has a key (automation, subject, period: an ISO week, a stage, an end date, a date). Its notification event id is a UUIDv5 of that key, and the notifications context stores one row per (person, event, kind) and now e-mails only people who had no row yet. A day that runs twice, or a condition that still holds tomorrow, sends nothing new.
5. **One daily job per automation, per organization** (`automations.<key>` on the S1.10 scheduler), so one that fails is retried alone. Budget thresholds keep their trigger in analytics; the handler that sends them moved from notifications to automations so it obeys the same switch.
6. **A new `automations` context, downstream.** It reads delivery, resourcing, people, billing, commercial and CRM only through functions in their application layers (`deadline_signals`, `handed_in`, `overdue_invoices`, `renewals_due`, `stale_deals`), and nothing depends on it (import-linter: five contracts). Its domain module is pure Python.
7. **Turning one off** is the only setting in R1: a switch per automation in Settings, Automations, for holders of `org.settings:manage`, audited (`automations.switched`). Thresholds are fixed.

## Consequences

- The commercial use case `renewal_reminders`, which emitted an event nobody consumed, became `renewals_due`, which returns the agreements due.
- In-app notifications have no list in the staff app yet; until it comes, the e-mail is what people see. The rows are kept for that list.
- The automation builder (FR-AUT-02, R3) can reuse the keys, the switch and the once-only delivery.
- A tenant time zone does not exist yet: "today" is the date when the daily run starts, as for the other daily jobs.
