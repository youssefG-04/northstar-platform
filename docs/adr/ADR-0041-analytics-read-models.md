# ADR-0041: Analytics read models

- **Status:** Accepted (7 Dec 2026, with slice S1.10, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** L-15, L-16, N-17; FR-ANA-01…03.
- **Context documents:** ADR-0017 (read models are rebuilt from source records); ADR-0021 (store UTC, show local); PRODUCT_REQUIREMENTS FR-ANA-01…03; BUSINESS_RULES L-15, L-16, N-17.

## Decision

1. **Analytics keeps five tables of its own**, each with tenant row-level security:
   - `ProjectMonth`: time, cost, fees, expenses and media by project and month;
   - `AgreementMonth`: fees billed to an agreement, and how many projects it funds;
   - `PersonWeek`: capacity, leave, logged, billable and booked time by person and week;
   - `Burn`: project budgets and the current retainer allowance, with the last alert sent;
   - `Refresh`: when the tenant was last built and reconciled, and what drift was found.

   They hold ids, not foreign keys. No other context writes or reads them; an import contract fails the build if one does.
2. **Analytics is the one place that reads across contexts.** It does this with literal SQL in `infrastructure/projections.py`, so the other contexts' models stay private. Rules it shares with billing come from those contexts' application functions and are not copied: retainer periods and usage, worked and waiting time, weekly capacity net of leave, and exchange rates.
3. **A tenant is rebuilt whole, in one transaction.** There are no incremental updates. Three things trigger a rebuild:
   - **Source events.** These events queue a rebuild 30 seconds later, and a cache key folds a burst of events into one rebuild:
     - approvals decided, invoices and credit notes issued, expenses approved;
     - leave approved or cancelled;
     - projects created or closed, agreements activated or changed.
   - **Nightly reconciliation.** It rebuilds, compares the totals before and after, and logs any drift (a missed event).
   - **The first read**, when a tenant was never built.

   Rebuilding everything is simple and always correct. The seeded demonstration agency (17 people, 3 projects, a few hundred records) rebuilds in about 0.1 s. When a tenant's rebuild takes more than about ten seconds, we move to rebuilding by month.
4. **A figure is a value or "unavailable" with its reasons**, and never an invented zero (L-15, N-17). The reasons are:
   - time without a standard cost;
   - fees not tied to one project;
   - an amount with no exchange rate to EGP;
   - nothing billed;
   - no capacity;
   - no budget.

   A sum is known only when every part is. The API sends `{value, reasons}`, and the screens show the reason in words.
5. **Revenue** is what issued invoices billed before tax, less credit notes, in the month of issue. Expense lines are not revenue. **Cost** is:
   - approved time at the standard cost of its job role on the day it was logged;
   - plus approved expenses that are not billed on to the client.

   The client's **media budget** is shown apart and is never revenue (L-16). Money is in EGP. An invoice whose base currency is EGP uses its own rate; other amounts use the day's rate, and a missing rate makes the figure unavailable.
6. **Fees billed to an agreement are never shared out between projects** (L-15):
   - If the agreement funds exactly one project, its fees are that project's.
   - Otherwise they stay with the agreement. The projects of such an agreement have no revenue or margin of their own, and the project view shows those fees on one line, "not tied to one project".

   By client and by agreement, the fees are known. The total is the same in every grouping.
7. **Budget and retainer burn** use logged time that was not rejected. A retainer's allowance is the current period's, by billing's own usage rules.
   - Crossing 80% and 100% sends one alert for each threshold, subject and period: e-mail and in-app, to the project manager or the client's account manager. The last threshold alerted survives rebuilds.
8. **Utilization** is billable time over capacity, for the weeks that start in the range. Leave and public holidays are taken out of capacity, so time off never lowers utilization. Weeks before anyone in the tenant recorded time or a booking are not counted, since nothing says how the agency worked then. The answer lists the weeks it counted, and the screen says how many.
9. **Access:**
   - Profitability needs `finance.cost:read`, and cost and margin need the `COST` class; without it they show as restricted.
   - Burn follows `delivery.projects:read` (projects) and `commercial.contracts:read` (retainers).
   - Utilization follows `resourcing.schedule:read`.
   - Scopes P, C, T and D map rows through projects managed, clients managed, and the units covered.
10. **Daily jobs have a scheduler.** `kernel.schedule` keeps a registry of daily jobs (`@daily`). One Celery beat entry, at 01:00 UTC, queues each job for each organization. Two jobs use it now:
    - analytics reconciliation;
    - overdue approval reminders, which had no scheduler before.

    Agreement renewal reminders wait for automations in S1.11, which will decide who hears them.

## Consequences

- Deploying needs a `celery beat` process beside the workers (S0.2).
- A context that adds a source of revenue, cost or time has to add its event to the analytics sources and its rows to the SQL. The reconciliation test would show the drift otherwise.
- Dashboards (S1.10b) read the same tables and add no figure without a source query (FR-ANA-05).
- Profitability by service, and utilization by job role, wait for a link that does not exist yet: time is recorded by job role, not by service, and people have no job role of their own.
