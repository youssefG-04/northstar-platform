# ADR-0026: Resource scheduler, Gantt and calendar views (hybrid)

- **Status:** Accepted (1 Dec 2026, user decision); the Gantt engine is chosen by the S0.6 spike (see "Gantt spike" below)
- **Evidence:** [S0.6_RESEARCH.md §4](../delivery/slices/S0.6_RESEARCH.md)

## Context

The resource scheduler's rules are:

- capacity per cell;
- hatched leave;
- confirmed and tentative bookings never summed;
- screen-reader cell summaries;
- keyboard moves.

In every library that has a resource timeline, those features are paid. Decision 10 says free only.

## Decision

| Need | Approach |
| --- | --- |
| **ResourceScheduler** | Built on our grid: TanStack Table + TanStack Virtual, with **dnd-kit** (MIT) for accessible drag |
| **Gantt** | **SVAR React Gantt MIT core** or a build on the same grid engine, chosen by a spike against RTL, keyboard, theming and 1,000-task performance. Paid SVAR PRO features are never used |
| **Calendar views** (deadlines, leave) | **FullCalendar**, MIT plugins only (daygrid, timegrid, list, interaction) |

## Excluded

| Product | Reason |
| --- | --- |
| DHTMLX Gantt | GPL, unsuitable for our closed front-end |
| Bryntum, Syncfusion | Commercial |
| FullCalendar premium, Schedule-X resource scheduler, SVAR PRO, DayPilot Pro | Paid |

## Gantt spike

The result is recorded in docs/delivery/slices/S0.6.md.
