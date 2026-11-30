# Frontend component specification

- **Implementation home:** `frontend/packages/ui` (FRONTEND_ARCHITECTURE §1).
- **Foundations:** [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md).
- **Base:** every component is built on accessible headless primitives (Radix) where one exists.

**Definition of done** for every component:

- typed props;
- stories covering all variants and **all five standard states** (DESIGN_SYSTEM §13) where data-bound;
- keyboard and screen-reader behaviour as specified;
- axe-clean;
- visual-regression baselines in {en, ar} × {light, dark};
- the RTL behaviour listed here;
- no hard-coded colours or physical (left/right) CSS.

## 1. Inventory

| Group | Components |
| --- | --- |
| Shell | AppShell, Sidebar, TopBar, OrgSwitcher, CommandPalette, BottomTabBar (PWA), PageHeader, Breadcrumbs |
| Actions | Button, IconButton, SplitButton, Menu, ShortcutHint, ConfirmDialog, TypedConfirmDialog |
| Inputs | TextField, TextArea, NumberField, **MoneyField**, **DurationField**, PercentField, Select, **Combobox** (async), **PeoplePicker**, **DateField / DateRangeField** (with Hijri display), Checkbox, Radio, Switch, **BilingualField**, RichTextEditor, FileDropzone, TagInput |
| Forms | Form, FieldGroup, ErrorSummary, FormFooter (sticky), EffectiveDatePicker (versioned settings) |
| Data display | **DataGrid**, FilterBar, SavedViewsMenu, ViewSwitcher, Board (kanban), **Timeline/Gantt**, **ResourceScheduler**, **TimesheetGrid**, Calendar, Tabs, DescriptionList, StatusBadge, Tag, Avatar/AvatarGroup, **MoneyText**, **QuantityText**, RelativeTime, ProgressMeter, **AllowanceMeter**, EmptyState, Skeleton, ErrorState, PermissionState, PlanLimitState |
| Records | **RecordLayout**, RecordHeader, NextActionStrip, AssociationsPanel, **ActivityTimeline**, CommentThread (internal or client visibility), VersionHistory |
| Workflow | **ApprovalCard**, ApprovalInbox, StateStepper (state-machine progress), **ProposalCard (AI)**, Stepper/Wizard |
| Viz | **KpiTile**, Sparkline, BarChart, LineChart, StackedBar, Donut (≤ 5 slices), Heatmap (utilization), ChartTableToggle, Legend, DateRangePresetControl |
| Files | FileList, FilePreview, **ProofingViewer** (R2) |
| Feedback | Toast, Banner, InlineAlert, Tooltip, Popover, Dialog, Drawer, JobProgress |
| AI | **AIPanel**, AnswerBlock (fact / calculation / prediction / recommendation), SourceChip, UsageMeter |
| Portal | PortalShell, BrandedHeader, ApprovalDetail (mobile-first) |

Components marked in bold have detailed specs below. The rest follow standard primitive behaviour (Radix and ARIA Authoring Practices).

## 2. Detailed specifications

### 2.1 CommandPalette

- **Purpose:** keyboard-first navigation and actions (UX principle 2).
- **Trigger:** ⌘K / Ctrl+K, or the search box in the TopBar.
- **Sections:**
  - recent items;
  - records (server search, debounced 150 ms, scoped by permission);
  - pages;
  - actions (registered by features, filtered by capabilities);
  - "Ask AI…" (hands the query to the AI panel).
- **Search:** Arabic normalization (alef forms, taa marbuta, diacritics) on the client for local items and on the server for records. Matches both `name_en` and `name_ar`.
- **Accessibility:** `role=dialog` containing a combobox and listbox; arrow and Enter navigation; Esc closes; announces the result count.
- **RTL:** the input and results mirror; shortcut hints keep their LTR glyphs.

### 2.2 MoneyField / MoneyText

- **Value:** `{ amount_minor: bigint-safe string, currency: ISO-4217 }`. There is never a float in state.
- **Input:**
  - Locale-aware parsing accepts both digit systems and both separators (`٤٥٬٠٠٠٫٠٠` and `45,000.00`).
  - Minor-unit precision follows the currency.
  - Negatives only where the domain allows them (credit notes are shown as negatives in totals, never typed as negatives).
- **Display:**
  - `MoneyText` uses tabular numerals.
  - Currency position follows the locale (`EGP 1,250.00` / `١٬٢٥٠٫٠٠ ج.م`).
  - Compact mode for tiles, with the full value in a tooltip.
  - **The currency is always shown.**
- **Accessibility:** the accessible name includes the currency.
- **RTL:** the number is an LTR island (`<bdi>`); the currency label sits per the locale pattern.

### 2.3 DurationField

- **Input** accepts `1:30`, `1.5`, `90m`, `١:٣٠`, and is stored as integer minutes.
- **Display:** `1h 30m` / `١ س ٣٠ د`.
- Spinbutton semantics. Arrow keys step by 15 minutes; Shift+arrow by 60.

### 2.4 BilingualField

- A paired English/Arabic input for client-facing names (ADR-0020). Each language input has the correct `dir` and `lang`.
- At least one is required. A "Show on client documents in: Arabic / English / both" hint links to the client's document language.
- Validation errors are per language.

### 2.5 DataGrid

- **Data contract:**
  - server-side cursor pagination (`next_cursor`);
  - sort and filter limited to allowlisted keys;
  - row identity by `id`;
  - masked fields are absent, and the column shows "—" with a lock tooltip when the user lacks the class (`visible_fields`).
- **Features:**
  - column visibility and order (saved per user and in saved views);
  - pinning of the first column (logical start);
  - virtualization (10k rows at 60 fps);
  - row selection with a bulk-action bar;
  - inline edit only for safe fields;
  - grouping (client, status);
  - totals row for money and time columns, with **per-currency subtotals, never mixed**;
  - density toggle.
- **Accessibility:**
  - `role=grid` with a roving tab index; arrow keys move between cells; Enter edits or opens; Space selects.
  - Header sort buttons announce the sort state.
  - The sticky header does not obscure focus (2.4.11): `scroll-padding-top`.
- **RTL:** column order mirrors; numeric cells align at the end; the checkbox column sits at the start.
- **Responsive:** container queries. Below 640 px the grid becomes a **card list**, with a primary field, two secondary fields and status. This is never a horizontally scrolling page; horizontal scroll is allowed only inside the grid region on tablets.
- **States:** skeleton rows; empty (no data vs no results); error per page fetch; permission.

### 2.6 FilterBar and SavedViews

- Chips for active filters; "Add filter" opens field-specific editors (date range presets, people, status, client, currency).
- Saved views are private or shared with a team (permission-checked), and one can be marked as the default.
- The URL reflects the filters (INFORMATION_ARCHITECTURE §4).

### 2.7 Board (kanban)

- Columns are states or stages. Cards show the title, client, assignee, due date, and value or estimate.
- **Drag has alternatives** (2.5.7): a card menu with "Move to → stage", and the keyboard (Space to pick up, arrows to move, Space to drop, Esc to cancel). Screen-reader live announcements accompany each step.
- **Guarded transitions** (for example Won or Lost needs a reason) open a dialog instead of dropping silently.
- RTL: column order mirrors.

### 2.8 Timeline / Gantt

- Rows are phases and tasks; bars run from start to due date; dependency arrows; milestones as diamonds; a today line.
- Zoom levels: week, month, quarter.
- **Editing:** drag a bar or its ends, with a single-pointer alternative through a date-edit popover. Dependency violations are flagged, never auto-fixed.
- **RTL:** time flows right → left (pending U3); arrows mirror.

### 2.9 ResourceScheduler

- **Rows:** people, or role placeholders, grouped by team or role. **Columns:** weeks (default) or days.
- **Cells:**
  - booked hours vs capacity, as a utilization bar;
  - colours: under (neutral), healthy (success), over 100% (danger, with an icon);
  - approved leave and holidays as a hatched overlay, so they are never mistaken for work.
- **Bookings:**
  - **Confirmed** bookings are solid.
  - **Tentative** bookings (from opportunities) are outlined or hatched, with a legend.
  - Totals never mix confirmed and tentative; the two appear on separate summary lines. This is a legacy planner rule.
- **Interactions:**
  - create by selecting a range, or with "+ Book";
  - move or resize by drag, with alternatives through the booking drawer (dates and hours fields) or the keyboard;
  - split;
  - convert tentative to confirmed when an agreement activates.
- **Data:** `GET /capacity` and `/bookings`, windowed by visible weeks with prefetch of ±4 weeks.
- **Accessibility:** a grid pattern; each cell has an accessible summary ("Nour, week 49: 32 of 40 hours, 8 hours leave").

### 2.10 TimesheetGrid

- **Layout:** rows are task or project lines. Columns run across the work week (from tenant policy, for example Sunday–Thursday in Egypt), plus a total.
- **Entry:** cell entry uses the DurationField parser; Tab moves along the row; there is a "copy last week's lines" action.
- **Validation:** an inline warning above 24 h per day or beyond capacity (D-8).
- **AI pre-fill (R2):** suggested lines from the calendar appear as ghost rows. Each needs explicit **Accept**; nothing is auto-saved as time.
- **States:** open, submitted (read-only, with "Recall" if not yet approved), approved (locked, with a lock icon), rejected (shows the reason, editable).
- **Mobile:** a day list with steppers, replacing the grid.

### 2.11 RecordLayout (object page)

```
┌ RecordHeader: [icon] Name (bilingual)  [StatusBadge]   key facts…        [Primary action] [⋯] ┐
├ NextActionStrip: "2 approvals waiting · Retainer at 86% · Invoice overdue 5d"  (each item → link) ┤
├ Tabs: Overview | Work | Money | Results | Activity | Files                                          ┤
├──────────── Main (tab content) ─────────────────────────┬──── AssociationsPanel ─────────────────┤
│                                                          │ Owner, team, dates, related records    │
│                                                          │ (collapsible; drawer below lg)         │
└──────────────────────────────────────────────────────────┴────────────────────────────────────────┘
```

- **Next action strip:** at most 3 items, computed server-side from blocking conditions (principle 1).
- **Immutable objects** (issued invoices, approved agreement versions) show a lock banner: "Issued invoices can't be edited. Create a credit note." That links to the correction path.
- **Activity tab:** an ActivityTimeline merging audit events, comments, status changes and system events, filterable by type.

### 2.12 ActivityTimeline / CommentThread

- Events are grouped by day, with the actor, action, a diff summary for edits (before → after for non-sensitive fields) and the reason when present.
- **Comments:**
  - The visibility selector (**Internal** by default, or **Visible to client**) is always shown.
  - Client-visible comments carry a distinct badge and border.
  - @mentions respect permissions.
- AI-executed actions show "Proposed by AI, confirmed by ⟨user⟩".

### 2.13 ApprovalCard / ApprovalInbox

- **Card:**
  - what (type and subject), who requested it, amount or hours, due or SLA, the policy reason ("over discount threshold 10%");
  - for client approvals, the exact version;
  - actions: Approve, Reject or Request changes (comment **required** for reject or request changes; comment optional for approve unless policy requires it).
- **Separation of duties:** if the viewer is the requester, the actions are disabled with an explanation (SOD-1).
- **Inbox:**
  - grouped by type, sorted by due date;
  - batch approve only for low-risk types (timesheets, leave), after a preview of the items;
  - never batch-approves financial documents.

### 2.14 AllowanceMeter / ProgressMeter

- A horizontal meter with a text label ("34 of 40 h · 85%"). Thresholds at 80% (warning) and 100% (danger), each with an icon, never colour alone.
- Overage is shown beyond the track with a hatched segment and a label ("+6 h overage").
- RTL: fills from the right.

### 2.15 KpiTile

- **Anatomy:**
  - label;
  - value (`display`, tabular numerals, compact above 6 digits, full value in a tooltip);
  - delta vs the comparison period (arrow icon, sign, colour; "↑ 12% vs last month");
  - optional sparkline;
  - drill-down link.
- **States:** "Unavailable: missing cost rates for 2 roles". The tile **never shows zero for missing data** (legacy L-15 spirit).
- **Overflow:** the value never wraps. It drops one size step, then abbreviates.

### 2.16 Charts (Bar, Line, StackedBar, Heatmap)

- Follow DESIGN_SYSTEM §8: fixed categorical order, thin marks, one y-axis, recessive grid.
- **Hover and focus:** crosshair and tooltip on lines and areas; per-mark tooltip on bars and cells. Keyboard navigation goes through the data points.
- **Labels:** legend for ≥ 2 series, plus direct labels for ≤ 4. Label collision avoidance: truncate long category labels with a tooltip (fixes the legacy overlap).
- **ChartTableToggle:** always present. It renders the same data as an accessible table.
- **Filters** sit in one row above the charts (a DateRangePresetControl plus dimension comboboxes).

### 2.17 AIPanel / AnswerBlock / ProposalCard

- **AIPanel:** a side drawer (end side), which becomes a full screen on mobile.
  - A context chip shows the current page or record.
  - Streaming answers; a stop button.
  - Usage meter for Owners and Admins.
  - Disabled state when the tenant hasn't opted in, explaining who can enable it.
- **AnswerBlock:** sections for **Facts**, **Calculations**, **Predictions** and **Recommendations**, each with a distinct label (not colour only), and SourceChips that link to records.
- **ProposalCard:**
  - The proposed action, in plain language.
  - A **dry-run diff** of the records that would change, before → after.
  - Validation result and expiry ("expires in 23 h").
  - Buttons **Confirm** (primary) and **Discard**.
  - Confirmation executes as the user and shows the resulting audit link.
  - Blocked proposals (policy or SOD) show why.

### 2.18 ProofingViewer (R2)

- Supports images, PDFs and video, with annotations: pins on an image or PDF, timecodes on video.
- Version compare side by side. Comments are bound to `subject_version`.
- **Portal mode** shows client-visible comments only.

### 2.19 TypedConfirmDialog

- Used for irreversible or high-impact actions:
  - issue an invoice above a threshold;
  - privileged role grant;
  - tenant export;
  - ownership transfer.
- Requires typing a confirmation phrase, which is the record number or name. Step-up re-authentication is chained when the policy requires it.

## 3. Shared behaviours

| Behaviour | Spec |
| --- | --- |
| Optimistic updates | Only for reversible, low-risk actions (task status, comments). Rolled back with a toast on failure. Never for money, approvals or permissions |
| Conflicts (412) | Dialog: "This record changed since you opened it," with "Review changes" (diff) or "Reload" |
| Long jobs | JobProgress (toast or panel) with live status; the user can leave the page; a notification arrives on completion |
| Unsaved changes | A route-leave guard on dirty forms; drafts are kept per user for builders |
| Keyboard shortcuts | Registered per page; `?` shows the list; never overrides browser or assistive-technology keys; configurable for Arabic keyboard layouts (shortcuts are bound to physical key codes) |
| Formatting | Every number, money, date and duration goes through `packages/i18n` formatters; there are no ad-hoc `toFixed` calls |
| Sensitive fields | A masked field renders "—" with a lock icon and a tooltip ("Restricted: compensation"). It is never omitted silently in a way that misaligns a layout |
