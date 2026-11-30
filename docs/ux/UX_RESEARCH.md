# UX research — Phase Six (Gate 6)

## 0. Method and limits

**Inputs:**

- Desk research on public design guidance and product documentation (sources at the end).
- Competitor UX evidence from Gate 2 (review-site themes).
- The legacy Northstar UI, as audited at Gate 1 and observed in the role-by-role browser checks.
- The personas (proto) from Gate 3.

**Not done yet:**

- Hands-on trials of the reference products (planned in the Gate 2 validation plan, step 3).
- Usability tests with Arabic-speaking agency staff.

The principles below are therefore **design hypotheses** to validate in the prototype tests (§7). Product observations marked **(K)** are product knowledge as of mid-2026, not re-verified in this phase.

## 1. What to learn from each reference product (adapt, don't copy)

| Product | Strength worth adapting | How it applies to Northstar | What not to copy |
| --- | --- | --- | --- |
| **Linear** | Speed as a feature; keyboard-first operation through a command menu that reaches every action by name (Linear changelog); opinionated defaults; minimal chrome (K) | A global command palette (⌘K / Ctrl+K) for navigation and actions; single-key shortcuts for high-frequency actions (log time, approve, assign); fast optimistic interactions for safe actions | Developer-centric vocabulary; issue-tracker density everywhere. Our users include account managers, finance staff and clients |
| **Stripe (Dashboard)** | Precise presentation of money; consistent object pages (summary, details, timeline of events); clear states for financial objects; strong empty states and inline guidance (K) | The Invoice, Agreement and Payment record pages follow one object-page pattern with an event timeline. Money is always shown with currency and status. Immutable objects say so, and point to the correction path (credit note) | Developer-API framing of business objects |
| **Notion** | Progressive disclosure; a consistent page model; slash commands for inserting structure (K) | Briefs, client reports and the knowledge parts of deliverables use a constrained block editor; structure is added inline | Unlimited flexibility. Agencies need **consistent** records for finance and reporting |
| **ClickUp** | Multiple views over the same data: list, board, Gantt, calendar, workload (K) | Tasks and projects offer list, board, timeline and calendar over the same query | Customization sprawl. ClickUp's most cited cons are the learning curve (1,753 G2 mentions) and missing features (2,040), and admin settings feel overwhelming (Gate 2). **Lesson: few, well-chosen views and settings** |
| **monday.com** | Approachability; colour-coded statuses; templates for quick start (K); ease of use praised in reviews (Gate 2) | Status colours are semantic and consistent across modules; template packs at onboarding | Colour as the only status signal (an accessibility issue); generic boards for financial workflows |
| **HubSpot** | Canvas principle "Clear": prioritization, visual hierarchy, contextual awareness, so the user takes the next right step. The CRM record pattern: properties, activity timeline, associated records (K) | The record-page layout for Company, Opportunity and Project: summary and next action, activity timeline, associations panel. "Next best action" slot on every record | Cluttered sidebars of every property; marketing-tool density |

Competitor complaints to design against (Gate 2):

- Scoro: learning curve and an unintuitive UI.
- Accelo: the client portal UI is inconsistent with the main app.
- Teamwork: slows down with volume.

**Design responses:**

- One design system for both apps (the portal shares components and patterns).
- Performance budgets (FRONTEND_ARCHITECTURE §10).
- Progressive disclosure of advanced settings.

## 2. Arabic and RTL research

| Topic | Guidance | Our rule |
| --- | --- | --- |
| Mirroring | Material: an RTL layout is the mirror image of LTR. Back and forward icons and forward-motion icons are mirrored. Clocks, clockwise refresh and physical objects are **not** (Material bidirectionality). Wikimedia Codex: icons without direction stay the same; list icons are mirrored. Mozilla: don't mirror icons by default; decide per icon | Layouts mirror automatically through logical properties. Icons carry a `mirror: true/false` flag in the icon registry, **false by default**, reviewed per icon (DESIGN_SYSTEM §7) |
| Numbers | Numbers stay left-to-right inside RTL text. Material shows numerals kept LTR in Arabic UIs | Numbers, money, codes and dates are isolated (`<bdi>`, `unicode-bidi: isolate`); tables align numbers at the logical end; digit style (Western or Arabic-Indic) is a user and tenant preference |
| Charts and timelines | Time axes in RTL locales commonly run right-to-left (K). This is a choice that must be consistent | Time-based charts, Gantt and scheduler **run right-to-left in Arabic** (the newest at the logical end). Validated with users in §7 tests; a setting is available if tests disagree |
| Typography | Arabic counters are proportionally smaller than Latin, so pairs need size or spacing adjustments (AIGA, Adelle Sans Arabic). Readex Pro was designed around Arabic legibility research (Google Design / Material). Noto Sans Arabic UI is recommended for UI controls (Ubuntu discussion). The faces must be tested at real UI sizes | Candidate pairs are tested in a type test (DESIGN_SYSTEM §3); Arabic text gets +1 size step and taller line-height |
| Mixed-script content | Agency content mixes Arabic with brand names and platform names (Instagram, TikTok). Proven in the PDF spike (R-6) | `dir="auto"` on user content; `<bdi>` for embedded Latin codes |
| Calendars | Saudi users may expect Hijri dates displayed alongside Gregorian (Gate 4 i18n) | Gregorian is the system of record; Hijri is optional secondary display |

## 3. Accessibility research (WCAG 2.2 AA)

WCAG 2.2 became a W3C Recommendation on 5 Oct 2023. It added criteria that directly affect our components:

| Criterion | Requirement | Affects |
| --- | --- | --- |
| **2.4.11 Focus Not Obscured (Minimum)** | The focused element is not fully hidden by sticky headers or footers | Sticky grid headers, bottom action bars, chat panel |
| **2.5.7 Dragging Movements** | Every drag has a single-pointer alternative | Kanban board, scheduler bookings, Gantt bars, grid column reorder |
| **2.5.8 Target Size (Minimum)** | At least 24×24 CSS px targets (with exceptions) | Dense grids, icon buttons, timesheet cells |
| **3.3.8 Accessible Authentication (Minimum)** | No cognitive-function tests at login | Login and MFA: passkeys and paste allowed; no CAPTCHA puzzles |
| 4.1.1 Parsing | Removed in 2.2 | — |

## 4. Legacy Northstar UX evidence (Gate 1 and earlier sessions)

**What worked:**

- Role-specific navigation.
- An expandable sidebar with independent scroll.
- A strict CSP-compatible UI.
- Phone-width layouts with no horizontal overflow (verified at 390 px).
- Bilingual navigation.
- A clear AI report structure that separates facts, calculations, predictions and recommendations.

**What failed or caused defects:**

- KPI values wrapping in tiles, and long values overflowing.
- A global table `min-width` clipping widgets.
- Chart labels overlapping.
- Inline-style restrictions forcing workarounds (`<progress>` instead of styled meters).
- Detail views that showed raw JSON in places (TRANSFORMATION_PLAN).
- Dense, hand-written HTML strings (TD-13).

**Lessons:**

- Number tiles need truncation and formatting rules.
- Tables need container-based responsive behaviour.
- Charts need label-collision handling.
- **No raw data structures in the UI.**

## 5. Persona-derived UX requirements

| Persona | Top UX needs | Implication |
| --- | --- | --- |
| P1 Owner | A 5-minute weekly review: margin, cash, capacity, risks | Owner home with "this week vs last" and drill-down to the client view (Client 360) |
| P2 Operations | See everyone's week at once; drag, or keyboard-move, bookings; see leave and holidays | Resource scheduler as a first-class screen; conflict highlighting |
| P3 Account manager | Retainer burn at a glance; one place for approvals; a monthly report in minutes | Client 360 page; allowance meter; AI-drafted report editor |
| P4 / P5 Sales | Fast pipeline updates; proposals from the catalogue; know whether we can deliver | Pipeline board; proposal builder with capacity and margin panel |
| P6 PM | Plan, assign within capacity, watch the budget | Project page with timeline, budget-burn and team-load tabs |
| P7 Team member | Today's work, quick time entry, minimal admin, Arabic UI | "My work" home; weekly time grid; mobile time entry; timer |
| P8 Lead / Head | Approvals in one inbox; fair workload | Unified approvals inbox; team load view |
| P9 Finance | Batch invoicing with confidence; compliance status | Invoice run review screen; e-invoice status column; exceptions first |
| P10 HR | Leave and policies; evaluation cycles | Policy editors with effective dates; evaluation workflow screens (R3) |
| P11 Client | Approve quickly on a phone, in Arabic; see results and invoices | Portal: mobile-first approval detail; results summary |

## 6. UX principles adopted (for the design system)

1. **Next right step.** Every page shows its primary action and its blocking items first (adapted from HubSpot Canvas "Clear").
2. **Fast by default.** Command palette, shortcuts, optimistic UI where safe, skeletons under 100 ms, no blocking spinners for reads (from Linear).
3. **Money is exact and explained.** Currency always shown; drill-down from every number to its source records; immutability and correction paths explicit (Stripe pattern plus legacy L-15).
4. **Consistent object pages.** One record-page anatomy across contexts (HubSpot and Stripe patterns).
5. **Few, strong views.** List, board, timeline and calendar where the data warrants it; no infinite customization (ClickUp lesson).
6. **Bilingual parity, not translation.** Arabic layouts are designed, mirrored and tested, not machine-flipped.
7. **People decide.** AI proposals are visibly proposals with a dry-run diff; approvals show who, what version and why.
8. **Accessible by construction.** WCAG 2.2 AA components; no colour-only signals; a table view behind every chart.

## 7. Research backlog (required before the design system is frozen for R1 build)

| # | Study | Method | Participants | Decision it informs |
| --- | --- | --- | --- | --- |
| U1 | Client 360 prototype | Moderated task tests (find margin, burn, results, next action) | 5 owners or AMs (≥ 3 Arabic-first) | Layout and metric selection for the Client 360 page |
| U2 | Capacity-aware proposal | Concept test | 5 sales or ops | Whether the capacity panel lives on the proposal or as a pre-check |
| U3 | RTL time axes | Preference and comprehension test on scheduler and charts | 8 Arabic-first users | Timeline direction in RTL |
| U4 | Type test | Reading speed and preference at 13/14/16 px with candidate font pairs | 8 Arabic-first users | Font family choice |
| U5 | Mobile approval (portal) | Unmoderated test | 6 client-side marketers | Portal approval flow |
| U6 | Timesheet entry | Time-on-task, grid vs list, with AI pre-fill | 6 team members | Time-entry default view |

## Sources

- [Linear changelog: command menu](https://linear.app/changelog/2019-12-18-new-command-menu)
- [Superhuman: command palette design](https://blog.superhuman.com/how-to-build-a-remarkable-command-palette/)
- [HubSpot Canvas design system](https://canvas.hubspot.com/)
- [HubSpot design principles (principles.design)](https://principles.design/examples/hubspot-design-principles)
- [HubSpot: building a design system](https://product.hubspot.com/blog/how-building-a-design-system-empowers-your-team-to-focus-on-people-not-pixels)
- [Material Design: bidirectionality](https://m2.material.io/go/design-bidirectionality)
- [Wikimedia Codex: bidirectionality](https://doc.wikimedia.org/codex/main/style-guide/bidirectionality.html)
- [Mozilla RTL guidelines](https://firefox-source-docs.mozilla.org/code-quality/coding-style/rtl_guidelines.html)
- [Adobe Spectrum: bidirectionality](https://spectrum.adobe.com/page/bi-directionality)
- [Material blog: Readex Pro legibility](https://material.io/blog/readex-pro-legibility-arabic-type-design)
- [Google Design: modernizing Arabic typography](https://design.google/library/modernizing-arabic-typography-type-design/)
- [AIGA: Adelle Sans Arabic](https://eyeondesign.aiga.org/adelle-sans-arabic-pairs-fluid-naskh-script-with-spirited-latin-characters/)
- [Ubuntu discussion: Noto Sans Arabic UI](https://discourse.ubuntu.com/t/request-better-arabic-font-for-ubuntu-20-04/14573/36)
- [Phrase: fonts for localization](https://phrase.com/blog/posts/how-to-select-fonts-when-localizing-apps-and-websites/)
- [W3C: What's new in WCAG 2.2](https://w3.org/WAI/standards-guidelines/wcag/new-in-22/)
- [GOV.UK: WCAG 2.2 detective skills](https://accessibility.blog.gov.uk/2024/03/13/wcag-2-2-detective-skills/)
- Gate 2 competitor evidence: [../research/GLOBAL_COMPETITIVE_RESEARCH.md](../research/GLOBAL_COMPETITIVE_RESEARCH.md)
