# ADR-0026: Resource scheduler, Gantt and calendar views (hybrid)

- **Status:** Accepted (1 Dec 2026, user decision). The Gantt engine was decided by the S0.6 spike: **build** (see "Gantt spike")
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

## Gantt spike (1 Dec 2026)

**Result: SVAR React Gantt 2.8.3 (MIT core) fails the hard requirements. The Gantt is built on the same grid and SVG engine as the resource scheduler.**

| Criterion | SVAR result |
| --- | --- |
| RTL | **Fail.** No RTL support in any package. In an RTL page the grid moves, but the timeline is not mirrored coherently: bars keep LTR positions against a mirrored scroll origin (the first bars land at x = −5,373 px), and the scale reads backwards |
| Keyboard | **Fail.** No roving focus; arrows do nothing; 1,000 tasks create 6,006 tab stops |
| Accessibility (axe) | **Fail.** `aria-conditional-attr`, `aria-valid-attr-value`, `color-contrast` |
| Performance | **Pass:** 1,000 tasks render in about 314 ms |
| License | MIT core. The features we would still need (resources, auto-scheduling, baselines) are PRO |

Evidence: docs/delivery/slices/S0.6.md, with a screenshot.
