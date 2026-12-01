# Design system — "Northstar DS" (foundations)

The principles come from [UX_RESEARCH.md §6](UX_RESEARCH.md). Components are specified in [FRONTEND_COMPONENT_SPECIFICATION.md](FRONTEND_COMPONENT_SPECIFICATION.md).

The tokens are **code-first**: one source of truth, in JSON with the Style Dictionary format. It generates:

- CSS custom properties;
- the Tailwind theme (logical properties only);
- the Figma variables library.

**Verification status:**

- **Colour:** the tokens live in `frontend/packages/ui/tokens/*.tokens.json` (DTCG 2025.10; the source of truth). Every allowed text and UI-boundary pair is listed in `tokens/contrast-pairs.json` and checked in **both themes** in CI by `packages/ui/scripts/check-contrast.mjs`: **84/84 pass WCAG AA** (42 pairs × 2 themes; dark mode redesigned in S0.5).
- **Charts:** the chart palette in §8 is checked in CI by `packages/ui/scripts/check-palette.mjs`, our own implementation of the method (OKLab, Machado 2009 colour-vision simulation, WCAG contrast). It reproduces the figures below exactly. All hard checks pass in both modes; there is one light-mode contrast warning that triggers the relief rule.
- **Typography:** Noto Sans Arabic + Noto Sans (ADR-0024), chosen by measurement; type test U4 confirms with users.

## 1. Brand stance

The look is calm, precise and professional: a neutral canvas, with one brand accent (violet) used **for actions and focus only**. This continues the legacy's charcoal-and-lavender identity in an accessible form.

Colour is semantic; decoration is minimal. Data and status carry the colour, not chrome.

## 2. Colour tokens

Token names are semantic (`color.text.primary`), never raw (`gray-900`). Components reference semantic tokens only.

### 2.1 Theme roles (light and dark)

**Redesigned in S0.5 (decision: redesign dark mode as a system).** Both themes define exactly the same roles; CI fails
if a role exists in one theme only. Dark mode is a **selected** palette, not an inversion: one warm-neutral ladder where
each layer is a fixed step lighter than the one below (page → surface → raised; subtle and hover for structure and
interaction), status colours tuned for dark surfaces, and lighter brand fills with dark text on them.

The values below are generated from `frontend/packages/ui/tokens/color.*.tokens.json`. Every text and UI-boundary pair in
`tokens/contrast-pairs.json` (42 pairs) is checked in **both** themes in CI: 84/84 pass WCAG AA.

| Role | Light | Dark | Use | Lowest checked contrast (light / dark) |
| --- | --- | --- | --- | --- |
| `bg.page` | `#F7F7F5` | `#111110` | App background (lowest layer) | — |
| `bg.surface` | `#FFFFFF` | `#191917` | Cards, panels, grid rows, chart surface | — |
| `bg.raised` | `#FFFFFF` | `#1F1F1D` | Menus, popovers, dialogs, drawers (highest layer) | — |
| `bg.subtle` | `#F1F0EC` | `#242422` | Grid header, side panels, input addons, skeletons | — |
| `bg.hover` | `#EBEAE5` | `#2B2B28` | Hover/pressed background for rows, menu items, ghost buttons | — |
| `bg.disabled` | `#EFEEEA` | `#262624` | Disabled control fill | — |
| `bg.overlay` | `rgb(24 24 27 / 0.45)` | `rgb(0 0 0 / 0.62)` | Scrim behind dialogs and drawers | — |
| `border.default` | `#E2E1DC` | `#30302C` | Decorative dividers and card outlines | — |
| `border.input` | `#8A8880` | `#76756D` | Form-control and focusable boundaries (WCAG 1.4.11, >= 3:1) | 3.31 / 3.57 (on `bg.page`) |
| `text.primary` | `#18181B` | `#EDECE8` |  | 14.71 / 12.01 (on `bg.hover`) |
| `text.secondary` | `#52514E` | `#C4C3BA` |  | 6.59 / 8.02 (on `bg.hover`) |
| `text.muted` | `#6B6A65` | `#A09F96` |  | 4.75 / 5.85 (on `bg.subtle`) |
| `text.disabled` | `#A1A09A` | `#65645E` | Exempt from contrast; never the only state cue | — |
| `brand.primary` | `#5B47D6` | `#9F92F3` | Primary buttons, selected navigation | — |
| `brand.hover` | `#4B39BF` | `#B1A6F6` |  | — |
| `brand.pressed` | `#3F2FA6` | `#C3BAF8` |  | — |
| `brand.subtle` | `#EEEBFC` | `#2A2645` | Selected rows, tabs and navigation | — |
| `brand.text` | `#4B39BF` | `#BAB0F8` | Brand-coloured text and links | 6.80 / 7.29 (on `brand.subtle`) |
| `brand.on` | `#FFFFFF` | `#121110` | Text and icons on brand fills | 6.33 / 7.08 (on `brand.primary`) |
| `focus.ring` | `#5B47D6` | `#BAB0F8` | 2px focus ring with 2px offset | 5.90 / 8.38 (on `bg.page`) |
| `success.text` | `#0F6B33` | `#5CC98A` |  | 5.89 / 7.32 (on `success.bg`) |
| `success.bg` | `#E7F5EC` | `#132B1D` |  | — |
| `success.border` | `#A8D8B9` | `#24563A` |  | — |
| `warning.text` | `#7A4E00` | `#F2BD45` |  | 6.59 / 8.73 (on `warning.bg`) |
| `warning.bg` | `#FFF4DB` | `#2F250B` |  | — |
| `warning.border` | `#EFCF86` | `#5A4614` |  | — |
| `danger.text` | `#B42318` | `#F4867B` |  | 5.75 / 6.60 (on `danger.bg`) |
| `danger.bg` | `#FDECEA` | `#351816` |  | — |
| `danger.border` | `#F2B9B3` | `#6B2A25` |  | — |
| `danger.solid` | `#C4321F` | `#F4867B` | Destructive buttons | — |
| `danger.solid-hover` | `#A82A1A` | `#F79E95` |  | — |
| `danger.on` | `#FFFFFF` | `#121110` | Text on danger.solid | 5.49 / 7.67 (on `danger.solid`) |
| `info.text` | `#1F5FAD` | `#7DB4F3` |  | 5.58 / 7.14 (on `info.bg`) |
| `info.bg` | `#E8F1FC` | `#12253D` |  | — |
| `info.border` | `#AECAEF` | `#224A75` |  | — |
| `chart.grid` | `#E8E7E2` | `#2C2C29` | Hairline gridlines | — |
| `chart.axis` | `#6B6A65` | `#A09F96` | Axis labels and ticks (text.muted) | — |

**State rules (both themes):**

| State | Rule |
| --- | --- |
| Hover | `bg.hover` behind rows, menu items, ghost and secondary buttons; brand and danger fills use their `hover` role |
| Pressed | `brand.pressed` for primary; `bg.subtle` for secondary and ghost |
| Selected | `brand.subtle` background with `brand.text` or `text.primary` |
| Focus | 2px `focus.ring` with 2px offset, ≥ 3:1 against page, surface and raised |
| Disabled | `bg.disabled` fill, `text.disabled`, `border.default`; never transparency, so contrast is predictable on any layer |
| Status | `*.text` on `*.bg` with a `*.border`; icon + label, never colour alone (§2.3) |
| Dialogs and menus | `bg.raised`, `border.default` hairline and the theme's shadow; the scrim is `bg.overlay` |
| Tables | Header `bg.subtle`, rows `bg.surface`, row hover `bg.hover`, selected `brand.subtle`, dividers `border.default` |
| Charts | Surface `bg.surface`, gridlines `chart.grid`, axis text `chart.axis`, series from §8 per theme |

**Rule:** a new colour pair must be added to `frontend/packages/ui/tokens/contrast-pairs.json` and pass in CI before it can be used.

### 2.3 Status semantics (UI)

| Meaning | Token family | Icon | Examples |
| --- | --- | --- | --- |
| Done / healthy / accepted | success | check-circle | Invoice paid, e-invoice accepted, timesheet approved |
| Attention / due soon / near limit | warning | alert-triangle | Retainer 80%, due in 2 days |
| Blocked / failed / over limit | danger | x-octagon | E-invoice rejected, budget 110%, overdue |
| Informational / in progress | info | info / clock | Submitted, syncing |
| Neutral / draft | text.secondary on bg.subtle | circle-dashed | Draft, not sent |

**A status is never shown by colour alone.** Every status badge has an icon **and** a text label (WCAG 1.4.1).

## 3. Typography

| Item | Decision |
| --- | --- |
| Families (ADR-0024; confirmed with users in type test U4) | **Noto Sans Arabic** and **Noto Sans**, variable fonts, self-hosted (SIL Open Font License). Chosen in S0.6 by measurement: the only candidate whose Arabic-Indic **and** Western digits are tabular, so money and grid columns align in both digit systems. IBM Plex Sans Arabic (the earlier proposal) has 10 different Arabic-Indic digit widths |
| Fallback stack | `"Noto Sans Variable", "Noto Sans Arabic Variable", "Noto Sans", "Noto Sans Arabic", system-ui, "Segoe UI", sans-serif`: Latin and Western digits from Noto Sans, Arabic and Arabic-Indic digits from Noto Sans Arabic |
| Figures | **Tabular numerals** (`font-variant-numeric: tabular-nums`) in grids, money, time and KPI tiles; proportional in prose |
| Weights | 400 regular, 500 medium (UI labels), 600 semibold (headings, emphasis). No more than three |
| PDFs | The same families embedded (spike R-6), so documents match the UI |

**Type scale** (rem; base 16 px):

| Token | Latin size / line-height | Arabic size / line-height | Use |
| --- | --- | --- | --- |
| `text.xs` | 12 / 16 | 13 / 20 | Meta, grid secondary line (avoid for essential content) |
| `text.sm` | 13 / 18 | 14 / 22 | Dense grids, form help |
| `text.md` | 14 / 20 | 15 / 24 | **Default UI text** |
| `text.lg` | 16 / 24 | 17 / 28 | Reading content, portal default |
| `heading.sm` | 16 / 22, 600 | 17 / 26 | Card titles |
| `heading.md` | 20 / 28, 600 | 21 / 32 | Page section titles |
| `heading.lg` | 24 / 32, 600 | 25 / 36 | Page titles |
| `display` | 32 / 40, 600 | 32 / 44 | KPI hero numbers only |

Arabic is set one step larger, with taller line-height, because Arabic counters are smaller and its ascenders and descenders are deeper (UX_RESEARCH §2). This is applied automatically under `:lang(ar)`.

## 4. Space, layout and density

- **Spacing scale** (4 px base): `0, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64`. Components use tokens `space.1…space.11`.
- **Breakpoints:** `sm 640`, `md 768`, `lg 1024`, `xl 1280`, `2xl 1536`. The layout reflows at `md` (sidebar becomes a drawer) and `sm` (bottom tab bar on PWA).
- **Grid:** a 12-column fluid content grid, with 24 px gutters at ≥ `lg` and 16 px below. Maximum content width is 1440 px for reading pages; planners and grids use the full width.
- **Density modes** (per user):

  | Mode | Row height | Control height |
  | --- | --- | --- |
  | Comfortable (default) | 44 px | 36 px |
  | Compact (grids and planners) | 36 px | 32 px |

  Target size never goes below **24 × 24 px** (WCAG 2.5.8).
- **Container-aware components:** tables and charts respond to their **container** width, not the viewport. This fixes the legacy global table `min-width` defect.

## 5. Shape, elevation and borders

| Token | Value | Use |
| --- | --- | --- |
| `radius.sm` | 4 px | Inputs, badges, chart bar ends (dataviz mark spec) |
| `radius.md` | 8 px | Cards, buttons, menus |
| `radius.lg` | 12 px | Dialogs, drawers, portal cards |
| `shadow.1` | light `0 1px 2px rgb(0 0 0 / .06)` · dark `… / .50` | Raised cards, sticky headers |
| `shadow.2` | light `0 4px 12px rgb(0 0 0 / .10)` · dark `… / .55` | Menus, popovers |
| `shadow.3` | light `0 12px 32px rgb(0 0 0 / .16)` · dark `… / .60` | Dialogs, command palette |

Flat surfaces have no shadow, only `border.default`. In dark mode, elevation is carried mainly by the lighter layer (`bg.raised`) plus the `border.default` hairline; the shadows are deeper only so they stay visible against dark pages.

## 6. Motion

- **Durations:** `fast` 120 ms (hover, press), `base` 200 ms (menus, toasts), `slow` 300 ms (drawers, dialogs). Easing is `cubic-bezier(.2,0,0,1)` (standard).
- Motion explains spatial change only, never decorates.
- `prefers-reduced-motion` turns transitions into fades or instant changes.
- **No motion on data refresh:** numbers update in place, without counting animations, because financial values must not "tick".

## 7. Iconography

- **Set:** [Lucide](https://lucide.dev) (ISC licence), 1.5 px stroke at 16 and 20 px; 24 px for mobile tab icons.
- **Mirroring registry:** each icon has `mirror: boolean`, default **false**.
  - **Mirror:** back and forward arrows, chevrons used as "next"/"previous", undo and redo, indent and outdent, list-bullet and text-align icons, "send", and directional progress.
  - **Never mirror:** clock, refresh (clockwise), media play, checkmarks, brand logos, charts, currency, the physical keyboard.

  The rules follow Material bidirectionality and Wikimedia Codex (UX_RESEARCH §2).
- Icons always pair with a visible label or an accessible name. Icon-only buttons have tooltips and `aria-label`.

## 8. Data-visualization tokens and rules

These are produced with the data-visualization method. The palette is the validated reference instance, re-validated against **our** surfaces.

**Categorical palette** (fixed order, never cycled):

| Slot | Light | Dark |
| --- | --- | --- |
| 1 blue | `#2a78d6` | `#3987e5` |
| 2 orange | `#eb6834` | `#d95926` |
| 3 aqua | `#1baf7a` | `#199e70` |
| 4 yellow | `#eda100` | `#c98500` |
| 5 magenta | `#e87ba4` | `#d55181` |
| 6 green | `#008300` | `#0ca30c` |
| 7 violet | `#6250d6` | `#9085e9` |
| 8 red | `#e34948` | `#e66767` |

**Validator results:**

| Check | Light (surface `#FFFFFF`) | Dark (surface `#1A1A19`) |
| --- | --- | --- |
| Lightness band | PASS | PASS |
| Chroma floor | PASS | PASS |
| CVD separation, worst adjacent | PASS, ΔE 9.1 | PASS, ΔE 8.4 |
| Normal-vision floor | PASS, ΔE 19.6 | PASS, ΔE 19.3 |
| Contrast vs surface | **WARN**: aqua 2.82, yellow 2.17, magenta 2.69 below 3:1 | PASS, all ≥ 3:1 |

**The light warning is binding:** every chart ships **visible direct labels or a table view**. We require both, as described below.

**Rules:**

- **Series limits:**
  - At most **8** series on adjacent-pair forms (bars, stacks, lines).
  - Scatter, bubble and small multiples are capped at **3** series (all-pairs validation). Beyond that, fold into "Other" or facet.
- **Colour follows the entity**, for example a client keeps its colour across filters.
- **Sequential** encoding uses a single blue ramp (100→700). **Diverging** uses blue ↔ red with a neutral grey midpoint (light `#F0EFEC`, dark `#383835`).
- **Chart status colours are reserved** (good `#0ca30c`, warning `#fab219`, serious `#ec835a`, critical `#d03b3b`). They are never used as a series colour, and always come with an icon and label.
- **Marks:** thin marks; 4 px rounded data-ends anchored to the baseline; 2 px lines; markers ≥ 8 px; a 2 px surface gap between adjacent fills; hairline gridlines; **one y-axis only** (no dual-axis charts).
- **Text** in charts uses text tokens, never the series colour.
- **Interaction and accessibility:**
  - Every chart has a hover or focus tooltip, a legend when it has ≥ 2 series (with direct labels when ≤ 4), and a **"View as table"** toggle.
  - A texture fill (45° and 135°) is available for print, forced-colours mode and the accessibility setting.
- **KPI tiles:**
  - The value uses `display` size with tabular numerals.
  - Compact formatting applies above 6 digits (for example `1.2M`, `١٫٢ مليون`), with the full value in a tooltip.
  - A delta shows vs the previous period, with an arrow icon plus colour plus sign.
  - Long values never wrap; they shrink one step, then abbreviate. This fixes the legacy KPI wrap defect.
- **RTL charts:** time runs right-to-left in Arabic, pending test U3. The y-axis sits at the logical start.

## 9. Theming and tenant branding

- **Themes:** light, dark and system (user preference).
- **Tenant branding** applies to the **portal and documents only**: logo plus one accent colour.
  - The accent is accepted only if it achieves ≥ 4.5:1 with its on-colour text and ≥ 3:1 against the surface. The settings UI computes this and auto-adjusts (darken or lighten) with a preview.
  - Brand colour never replaces semantic status colours.
- **Staff app:** Northstar brand only. This keeps one consistent product across tenants and lowers support cost.

## 10. Content and voice

- **Voice:** clear, calm, specific. Say what happened and what to do next. Errors: "We couldn't issue this invoice because the tax code is inactive. Choose an active tax code." Never blame the user.
- **Bilingual:** Arabic copy is written by native writers in Modern Standard Arabic, with an agency-friendly tone, not literal translation. Technical brand terms (Instagram, ROAS) stay in Latin script where agencies use them that way.
- **Numbers and money:** always with currency (`EGP 89,718.00` / `٨٩٬٧١٨٫٠٠ ج.م`). Use the user's digit preference. Never mix currencies in one total.
- **Dates:**
  - Relative for recent activity ("2h ago").
  - Absolute for deadlines and finance ("30 Nov 2026").
  - Optional Hijri secondary display.
- **Empty states** say what this place is for and offer the first action. **Never show sample data as if it were real**, a principle inherited from the legacy rules.

## 11. Accessibility baseline (WCAG 2.2 AA)

- Contrast per §2 (CI-checked).
- Visible focus: a 2 px `focus.ring` with offset, **never removed**.
- Focus is not obscured by sticky elements: scroll padding equals the sticky header height (2.4.11).
- Keyboard access to everything; roving tab index in grids and planners; documented shortcuts; no keyboard traps.
- Every drag has a single-pointer and keyboard alternative: a "Move to…" menu and arrow keys (2.5.7).
- Targets are at least 24 × 24 px (2.5.8).
- Forms: visible labels (no placeholder-only fields); errors linked with `aria-describedby`; an error summary on submit.
- Authentication: passkeys and password managers supported, paste allowed, no cognitive tests (3.3.8).
- Status messages use `aria-live` regions. Toasts don't steal focus.
- Language: `lang` on the root and on mixed-language fragments; `dir` set correctly.

## 12. RTL rules

1. Logical properties only (lint-enforced): `margin-inline-start`, `inset-inline-end`, `text-align: start`.
2. Layout mirrors: sidebar on the right, back arrows point right, progress fills right → left.
3. Inside an RTL interface, numbers, money, codes, emails and URLs are LTR islands (`<bdi>`).
4. Grids: column order mirrors; numeric columns align at the logical end; checkbox column at the logical start.
5. Mixed user content uses `dir="auto"` per paragraph or cell.
6. Visual regression tests cover every page template in {en, ar} × {light, dark} × {desktop, mobile}.

## 13. Standard states (every data surface implements all five)

| State | Pattern |
| --- | --- |
| Loading | Skeletons matching the final layout (appear after 100 ms; no layout shift) |
| Empty | Purpose plus a primary action plus a "learn more" link. Separate variants for "no data yet" and "no results for these filters" (with "Clear filters") |
| Error | What failed, a retry action, and the request ID (copyable). Partial failures are scoped to the widget, not the page |
| No permission | "You don't have access to this", plus who can grant it. No data leaks through counts or titles |
| Plan limit | Explains the entitlement and shows the upgrade path (Owner) or who to ask (others). Never partial data |

## 14. Governance

- **Source of truth:** `packages/ui/tokens/*.tokens.json` (DTCG 2025.10). **Style Dictionary 5** (ADR-0027) builds the CSS variables (light, dark, system, Arabic type scale) through `scripts/build-tokens.mjs`; CI fails if the generated file is stale. Tailwind maps its theme onto those variables and its default palette is switched off. The Figma variables path uses standard DTCG tooling (Tokens Studio or a Figma-variables exporter) when design work starts in Figma.
- **CI checks:**
  - contrast script (§2);
  - palette validator (§8);
  - lint rules (logical properties, icon mirroring flag present, no hard-coded colours);
  - visual regression (§12).
- **Versioning:** semantic versioning for `packages/ui`, with a changelog. Breaking token changes require a migration note.
- **Contributions:** design and engineering pair review. A new component needs a spec entry in FRONTEND_COMPONENT_SPECIFICATION, stories with all states, accessibility tests, and RTL screenshots.
