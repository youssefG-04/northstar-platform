# ADR-0025: Charts — visx with design-system components and adaptive RTL

- **Status:** Accepted (1 Dec 2026, user decision); a 2-day spike confirms Bar and Line before the other types
- **Evidence:** [S0.6_RESEARCH.md §3](../delivery/slices/S0.6_RESEARCH.md)

## Decision

1. **visx** (MIT) supplies scales, shapes and axes. `packages/ui` builds Bar, Line, StackedBar and Heatmap to DESIGN_SYSTEM §8 and FRONTEND_COMPONENT_SPECIFICATION §2.16: SVG; keyboard focus through data points; direct labels; legend; "View as table"; texture fill.
2. **Adaptive RTL** (user decision 7). Each chart declares the semantics of its axes, and the component applies:

   | Element | Rule |
   | --- | --- |
   | Text (titles, labels, legends, tooltips, table) | Follows the UI direction; numbers as `<bdi>` islands with the user's digit preference |
   | Categorical axes | Mirrored in RTL |
   | Time axes | Per-chart setting, default right → left in Arabic (U3 confirms); LTR-sourced comparisons may keep left → right with an arrow cue |
   | Value axes | Never inverted |
   | Scatter | Not mirrored |
   | Y-axis | At the origin of the category or time axis |

## Alternatives considered

| Option | Why not |
| --- | --- |
| Apache ECharts | Canvas marks are not keyboard-focusable; no RTL mode; the design system's mark rules are hard to enforce |
| Recharts | Direct labels, keyboard navigation and texture need workarounds |
| Chart.js | Canvas accessibility limits |

## Consequences

We build and test four chart types ourselves. In exchange, accessibility, RTL and design-system conformance are ours to guarantee, and the dependency is small (about 50 KB gzip).
