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

## Implementation (S1.5b, 3 Dec 2026)

**Gantt** (`packages/ui/src/gantt`): built as decided.
- **Geometry** is a pure module with unit tests:
  - whole UTC days, both ends included;
  - time mirrored in RTL by computing x from the right edge, inside a `dir="ltr"` scroller so scroll arithmetic stays the same in both languages.
- **Drawing:** an SVG (bars, phase summaries, milestone diamonds, dependency elbows, a today line), hidden from screen readers.
- **Grid:** a grid of names and dates with **one tab stop** (roving focus, arrows mirrored in RTL) carries everything the drawing shows, in words. This includes dependency clashes, which are flagged and never fixed (D-4).
- **Dragging** uses native pointer events (move, or either end), not dnd-kit. Bars slide along a continuous time axis rather than between drop zones. The keyboard and single-pointer alternative (WCAG 2.5.7) is the dates dialog.
- **Not virtualized.** The task list returns at most 500 tasks per project, well within the spike's measured SVG budget. Row virtualization comes with the resource scheduler (S1.6), which needs it.

**Calendar:** **FullCalendar 7.1.5** (MIT) with `temporal-polyfill` 1.0.9 (MIT).
- **Packaging:** in v7 the view plugins ship inside `@fullcalendar/react` (`/daygrid`, `/list`); the separate v6 plugin packages are not used.
- **Views:** only the free month and list views.
- **Theme:** the classic theme, with its palette variables mapped to our tokens (`pages/calendar/calendar.css`), so light, dark and contrast follow the design system.
- **Locale:** `ar-EG` (Arabic-Indic digits, Saturday first) and `en-GB`, as in the rest of the app.
- **Toolbar:** our own (labels, keyboard, RTL).
- **Accessibility:** events are links, at least 24 px high.
- **Loading:** the calendar is a lazy route chunk (65 KB gzip), outside the initial bundle.

