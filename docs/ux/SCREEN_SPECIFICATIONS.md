# Screen specifications

Every screen follows a page type from [INFORMATION_ARCHITECTURE.md §3](INFORMATION_ARCHITECTURE.md), uses components from [FRONTEND_COMPONENT_SPECIFICATION.md](FRONTEND_COMPONENT_SPECIFICATION.md), and implements the five standard states ([DESIGN_SYSTEM.md §13](DESIGN_SYSTEM.md)).

- **Wireframes** are drawn left-to-right. The Arabic layout is the mirror image (DESIGN_SYSTEM §12) unless a note says otherwise.
- **API endpoints** are from [../architecture/API_SPECIFICATION.md](../architecture/API_SPECIFICATION.md).

## 1. Screen catalogue

| ID | Screen | Type | Route | Primary roles | Rel |
| --- | --- | --- | --- | --- | --- |
| S-01 | Login, MFA, reset, invitation | Auth | `/login` … | All | R0 |
| S-02 | Onboarding wizard | Wizard | `/onboarding` | Owner, Admin | R1 |
| S-03 | Owner / Executive home | Dashboard | `/home` | Owner, Exec | R1 |
| S-04 | Operations home | Dashboard | `/home` | Ops | R1 |
| S-05 | Account manager home | Dashboard | `/home` | AM | R1 |
| S-06 | Sales home | Dashboard | `/home` | Sales | R1 |
| S-07 | PM home | Dashboard | `/home` | PM | R1 |
| S-08 | My work (team member home) | Inbox + list | `/my-work` | Everyone with tasks | R1 |
| S-09 | Finance home | Dashboard | `/home` | Finance | R1 |
| S-10 | HR home | Dashboard | `/home` | HR | R1 |
| S-11 | Command palette | Overlay | ⌘K | All | R0 |
| S-12 | Approvals inbox | Inbox | `/approvals` | Approvers | R1 |
| S-13 | Notifications | Inbox | panel | All | R1 |
| S-14 | AI panel | Drawer | any page | Opted-in tenants | R1 |
| S-20 | Clients index | Index | `/clients` | Sales, AM, Owner | R1 |
| S-21 | **Client 360** | Record | `/clients/:id` | AM, Owner, Ops, Finance | R1 (Results tab R2) |
| S-22 | Pipeline | Index (board) | `/pipeline` | Sales | R1 |
| S-23 | Opportunity | Record | `/opportunities/:id` | Sales | R1 |
| S-24 | **Proposal builder** | Builder | `/proposals/:id/edit` | Sales | R1 (capacity panel R3) |
| S-25 | Agreement | Record | `/agreements/:id` | Sales Mgr, Finance, AM | R1 |
| S-26 | Change order | Record + builder | `/change-orders/:id` | AM, Finance | R1 |
| S-30 | Projects index | Index | `/projects` | PM, Ops | R1 |
| S-31 | Project | Record (tabs: overview, tasks, timeline, budget, team, deliverables) | `/projects/:id` | PM | R1 |
| S-32 | Tasks | Index (list, board, calendar) | `/tasks` | All | R1 |
| S-33 | Deliverable and review | Record | `/deliverables/:id` | Contributors, reviewers | R1 (proofing R2) |
| S-40 | **Schedule (resource planner)** | Planner | `/schedule` | Ops, PM, leads | R1 |
| S-41 | **My time (timesheet week)** | Planner | `/time/week/:w` | All staff, contractors | R1 |
| S-42 | Timesheet approvals | Inbox | `/timesheets/approvals` | Leads, PMs | R1 |
| S-43 | People and person | Index + record | `/people/:id` | HR, leads | R1 |
| S-44 | Leave | Index + calendar | `/leave` | All | R1 |
| S-45 | Evaluations | Record + workflow | `/evaluations/:id` | HR, leads, employees | R3 |
| S-50 | Invoices index | Index | `/invoices` | Finance | R1 |
| S-51 | **Invoice run** | Wizard + review | `/invoice-runs/:id` | Finance | R1 |
| S-52 | **Invoice** | Record | `/invoices/:id` | Finance, AM (read) | R1 |
| S-53 | Payments and allocation | Index + dialog | `/payments` | Finance | R1 |
| S-54 | Expenses | Index + record | `/expenses` | All, Finance | R1 |
| S-60 | Insights dashboards | Dashboard | `/insights/:d` | Per role | R1 |
| S-61 | Client report editor | Builder | `/reports/:id` | AM | R2 |
| S-62 | Client results | Dashboard | `/clients/:id/results` | AM, Owner | R2 |
| S-70 | Settings: organization and legal entities | Settings | `/settings/organization` | Owner, Admin | R1 |
| S-71 | Settings: members and roles | Settings | `/settings/members` | Owner, Admin | R0/R1 |
| S-72 | Settings: policies (effective-dated) | Settings | `/settings/policies` | Owner, HR, Finance | R1 |
| S-73 | Settings: integrations | Settings | `/settings/integrations` | Admin, Finance | R1/R2 |
| S-74 | Settings: AI | Settings | `/settings/ai` | Owner | R1 |
| S-75 | Admin: subscription, export, support access | Settings | `/settings/admin` | Owner | R1 |
| P-01 | Portal home | Dashboard | `/portal` | Client users | R1 |
| P-02 | **Portal approval detail** | Record | `/portal/approvals/:id` | Client approvers | R1 |
| P-03 | Portal invoices | Index + record | `/portal/invoices` | Client users | R1 |
| P-04 | Portal results and reports | Dashboard | `/portal/results` | Client users | R2 |
| P-05 | Portal requests | Index + form | `/portal/requests` | Client users | R2 |

## 2. Detailed specifications (critical screens)

### S-03 Owner / Executive home

```
┌ Header: "Good morning, Karim"   [Date range: This week ▾ vs Last week]   [Ask AI] ┐
├ KPI tiles (6): Revenue recognized | Margin % | Cash collected | Overdue AR | Utilization | Pipeline (confirmed / weighted) ┤
├──────────────────────────── Clients by margin (bar, table toggle) ──────┬─ Needs your attention ──────┤
│ sorted by margin % with trend arrows; click → S-21                      │ • 2 agreements to approve    │
│                                                                         │ • Retainer overage: 3 clients│
├──────────────────────────── Capacity next 4 weeks (heatmap by team) ────│ • Invoice rejected by ETA (1)│
│ confirmed vs tentative shown separately                                  │ • Privileged grant request  │
└─────────────────────────────────────────────────────────────────────────┴─────────────────────────────┘
```

- **Data:** `GET /dashboards/owner?from&to&compare=previous_period` (read models only). Each tile drills down to a filtered list.
- **Rules:**
  - Margin and cost need `COST`.
  - A tile shows "Unavailable" with the reason when inputs are missing, for example missing cost rates.
  - Never a fabricated zero.
- **Mobile:** tiles become a 2-column grid; charts become stacked cards with "View as table" first.
- **Acceptance:** J11 in ≤ 10 minutes; every figure drills down to records.

### S-08 My work

```
┌ Header: "My work"  [Today | This week | Overdue]                                 [Start timer ▶] ┐
├ Strip: "Timesheet for week 48 not submitted · 2 deliverables returned for changes"                  ┤
├ Grouped list: Overdue / Today / This week / Later                                                   ┤
│  ☐ Design Ramadan carousel — Nile Foods · Due today · Est 4h · [Log time] [Status ▾]              │
│  ☐ Copy for TikTok series — Cairo Bites · Due Thu · Est 2h                                          │
├ Side (lg+): Deliverables awaiting my review · My bookings this week (32/40h) · Leave balance       ┤
└─────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Data:**
  - `GET /tasks?filter[assignee]=me&sort=due_date`;
  - `GET /deliverables?filter[reviewer]=me&status=submitted`;
  - `GET /bookings?person=me&week=current`;
  - `GET /leave-balances?person=me`.
- **Interactions:** inline status change (optimistic, reversible); "Log time" opens a DurationField popover. Keyboard: `j`/`k` to move, `t` to log time, `s` to change status.
- **Mobile:** this is the default tab. The list becomes cards, and the timer is a floating action button at the logical end.

### S-21 Client 360

```
┌ RecordHeader: [logo] Nile Foods  شركة النيل للأغذية  [Client ●]  AM: Salma · Since 2024 · EGP   [New ▾] [⋯] ┐
├ NextActionStrip: Retainer at 86% (Content) · 1 approval waiting 3d · Invoice INV-…42 overdue 5d               ┤
├ Tabs: Overview | Work | Money | Results (R2) | Activity | Files                                                  ┤
├ Overview ──────────────────────────────────────────────────────────┬ Associations ───────────────────────────┤
│ KPI: Margin MTD 31% (↓4 pts) | Fees MTD EGP 120k | Hours 214 | AR   │ Contacts (3) · Agreements (2)          │
│ Allowance meters per service (AllowanceMeter):                      │ Projects (4) · Opportunities (1)       │
│   Social mgmt   34/40h ████████░  85%                               │ Portal users (2) · Channels (R2)       │
│   Design        18/20 deliverables  90% ⚠                           │                                         │
│ Margin trend (6 months, line) · Results vs goals (R2, line+targets) │                                         │
│ Recent activity (timeline excerpt)                                  │                                         │
└─────────────────────────────────────────────────────────────────────┴─────────────────────────────────────────┘
```

- **Tabs:**

  | Tab | Contents |
  | --- | --- |
  | Work | Projects, open tasks, deliverables and approvals for the client |
  | Money | Agreements and versions, retainer periods, change orders, invoices, payments, AR, margin by service (`COST`) |
  | Results (R2) | Connected channels, metrics vs goals, published reports |
  | Activity | Unified timeline |
  | Files | All client files |

- **Data:**
  - `GET /companies/:id` and `GET /dashboards/client?company_id`, from the `analytics.client_financials` and `retainer_burn` read models;
  - `GET /results?company_id` (R2).
- **Permissions:**
  - Without `COST`, margin and cost elements show the restricted state. Fees and hours stay visible if permitted.
  - Without the Money module, the tab is hidden.
- **Acceptance (U1):**
  - Users find margin, burn, results and next action in ≤ 60 seconds.
  - Every number links to its source.
  - In Arabic: the bilingual name shows Arabic first, and meters fill right-to-left.

### S-24 Proposal builder

```
┌ Header: Proposal PR-2026-031 v2 · Draft · Nile Foods · EGP · Legal entity: Northstar Digital (EG)  [Preview PDF] [Submit] ┐
├ Lines (editor) ──────────────────────────────────────────────────────────────┬ Summary (sticky) ─────────────────┤
│ + Add service ▾ (catalogue search, bilingual)                                │ Subtotal        EGP 78,700.00      │
│ ┌ Social media management · 1 month · EGP 45,000 · Tax: VAT 14% · ⋯ ┐      │ Discount 5%     −3,935.00          │
│ ┌ Product shoot · 2 days · EGP 12,500 · VAT 14% ┐                         │ VAT 14%         10,467.10          │
│ Terms, validity, payment terms (BilingualField for client-facing text)       │ Total           EGP 85,232.10      │
│                                                                              │ Margin est. 34% (COST only)        │
│                                                                              │ ⚠ Discount > 3% needs approval     │
│                                                                              │ Capacity (R3): Designer wk 50–51   │
│                                                                              │   over by 12h — suggest start +1wk │
└──────────────────────────────────────────────────────────────────────────────┴────────────────────────────────────┘
```

The figures shown are illustrative. Totals are computed server-side.

- **Behaviour:**
  - Lines default to the rate-card price. Overrides are allowed, with a visible "custom price" tag.
  - Taxes come from the legal entity's tax codes.
  - Totals come from the server preview endpoint, never computed only on the client.
  - Policy warnings show inline (discount threshold, so approval is required, L-7).
  - Autosaved draft. Submitting creates an immutable submitted version (L-6).
- **PDF preview:** the bilingual template (spike R-6), in the client's document language.
- **Acceptance:** a 5-line proposal in ≤ 10 minutes (J2); totals match the server to the minor unit; RTL preview correct.

### S-40 Schedule (resource planner)

```
┌ Header: Schedule  [Group: Team ▾] [Weeks ▾ 49–56] [Show tentative ☑] [Filters] [+ Book]                         ┐
├ Summary: Capacity 1,520h · Confirmed 1,284h (84%) · Tentative +210h · Over-allocated: 3 people                   ┤
├ Row            │ W49           │ W50            │ W51            │ W52 (holiday ▨) │ …                            ┤
│ ▾ Creative     │               │                │                │                 │                              │
│   Nour (Des.)  │ 32/40 ███▒    │ 44/40 █████ ⚠ │ 24/40 ██ ▨8h   │ 16/24 ▨         │                              │
│     Nile Foods ▬▬▬▬ Cairo Bites ▬▬   tentative: Delta Bank ┅┅┅┅                                                      │
│   Ahmed (Vid.) │ …                                                                                                │
│ ▾ Role placeholders: Video editor (unfilled) 20h W50 ┅┅                                                          │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────────────┘
Drawer (on select): booking details — person/role, project or opportunity, weekly hours, confidence, notes; [Split] [Move to…]
```

- **Data:** `GET /capacity?from&to&group_by=team`; `GET /bookings?from&to`; leave and holidays come in the capacity payload.
- **Interactions:** see ResourceScheduler (FRONTEND_COMPONENT_SPECIFICATION §2.9). Drag has alternatives (2.5.7).
- **Rules:**
  - Over 100% shows the danger icon and text.
  - Leave is hatched and not bookable without an override, which needs a reason.
  - Tentative bookings are never summed into confirmed totals.
- **RTL:** weeks run right → left, pending U3. Row headers sit at the logical start.
- **Desktop-first:** below `md`, the screen is a read-only list by person ("my bookings").
- **Acceptance:** J4 in ≤ 30 minutes; keyboard-only booking move works; screen-reader cell summaries are correct.

### S-41 My time (timesheet week)

```
┌ Header: Week 48 · 24–28 Nov 2026 (Sun–Thu)  [◀ ▶]  Status: Open  [Copy last week] [Submit week] ┐
├ Line                         │ Sun │ Mon │ Tue │ Wed │ Thu │ Total │                                 ┤
│ Nile Foods · Ramadan carousel│ 3:00│ 2:30│     │ 4:00│     │  9:30 │ billable ✓                      │
│ Internal · Team meeting       │ 1:00│     │ 1:00│     │ 1:00│  3:00 │ non-billable                    │
│ + Add line (task search)                                                                            │
│ Suggested from calendar (R2): "Client call — Cairo Bites, Tue 11:00–12:00"  [Accept] [Dismiss]     │
├ Totals │ 4:00│ 2:30│ 1:00│ 4:00│ 1:00│ 12:30 / 40:00 capacity (leave Thu 8h ▨)                       ┤
└────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Data:**
  - `GET /time-entries?week`;
  - `GET /timesheets?week&person=me`;
  - `POST/PATCH /time-entries`;
  - ⚙ `/timesheets/:id/submit`.
- **Rules:**
  - The work week comes from tenant policy.
  - At most 24 h per day (D-8).
  - Submitted entries are read-only; "Recall" is allowed before approval. Approved entries are locked.
- **Mobile:** a day-by-day list with DurationField steppers and a sticky "Submit week" button.
- **Acceptance:** J5, a week submitted in ≤ 3 minutes (U6).

### S-12 Approvals inbox

- **Layout:**
  - On the left, the list grouped by type: Timesheets (12), Leave (3), Expenses (2), Discounts (1), Agreements (1), Invoices over the threshold (0), Development plans (R3).
  - On the right, detail as an ApprovalCard with context: the timesheet grid, leave impact on bookings, the expense receipt preview, the discount vs policy.
- **Batch:** allowed for timesheets and leave, after a preview list. Disabled for money documents.
- **Separation of duties:** the requester's own items appear in "Waiting on others", never in "Needs your decision".
- **Data:** `GET /approvals/inbox`, plus a type-specific detail endpoint.
- **Acceptance:** J6 SLA; batch approval of 10 timesheets in ≤ 1 minute after preview.

### S-51 Invoice run

1. **Step 1, scope:** legal entity, period, agreement types, clients (all by default).
2. **Step 2, proposals:** the job runs (JobProgress), then shows the drafts grouped by client.
   - **Exceptions first:** missing tax code, unapproved timesheets in the period (with a link to chase), currency mismatch, closed agreement, e-invoice profile incomplete.
   - Each draft shows its source lines (schedule item, retainer period fee and overage, approved time, rebillable expense) with links.
3. **Step 3, review:** edit draft lines (description and tax only, not the sourced quantities), remove drafts, add manual lines with a reason.
4. **Step 4, issue:** a summary with counts and totals **per currency**. A TypedConfirmDialog above the tenant threshold.
   - Issuing is idempotent per draft.
   - Post-issue, the e-invoice status column updates live (pending → accepted or rejected).

- **Data:** ⚙ `POST /invoice-runs` → job; `GET /invoice-runs/:id`; ⚙ `/invoices/:id/issue` (batched by the client, each with an Idempotency-Key).
- **Acceptance:** J9 in ≤ 45 minutes for 30 agreements; nothing billed twice (source-line traceability); rejection handling verified.

### S-52 Invoice (record)

- **Header:** number, client, legal entity, issue and due dates, currency, total (MoneyText), status badges (issued, paid or partially paid) and an e-invoice badge (accepted, with the authority UUID copyable).
- **Lock banner** when issued: "Issued invoices can't be edited. Create a credit note." That links to the credit-note flow (Finance Manager).
- **Tabs:**
  - **Lines:** source links per line.
  - **Payments:** allocations.
  - **E-invoice:** submissions, attempts and errors in the provider's language, plus the Arabic translation.
  - **Activity.**
  - **PDF:** preview and download in Arabic and English.
- **Acceptance:** every line traces to its source; the immutability UI matches the backend (409 never appears as a surprise).

### S-14 AI panel

- **Layout:** an end-side drawer, 420 px, that resizes; full screen on mobile.
- **Header:** context chip ("Client: Nile Foods"), model status, usage (Owner).
- **Answer layout:** an AnswerBlock with labelled sections (Facts / Calculations / Predictions / Recommendations) and SourceChips. A **ProposalCard** list holds pending proposals, each with a diff and an expiry.
- **States:**

  | State | Message |
  | --- | --- |
  | Disabled for tenant | Explains the opt-in and who can enable it (S-74) |
  | Over cap | Explains the limit and the reset date |
  | Provider down | Explicit unavailable state; no simulated answer (legacy principle) |

- **Acceptance:** J14. Proposals are never executed without Confirm; every answer number has a source chip.

### P-01 Portal home and P-02 Portal approval detail (mobile-first)

```
P-01 (mobile)                         P-02 (mobile)
┌ [Agency logo]  Nile Foods  ع/EN ┐   ┌ ← Ramadan carousel · v3 ─────────────┐
│ Waiting for you (2)            │   │ [ asset viewer: swipe pages ]          │
│  ▸ Ramadan carousel · due Thu  │   │ Requested by Salma · due Thu 3 Dec    │
│  ▸ Change order CO-12 · EGP 8k │   │ Comments (client-visible) (2)          │
│ Latest results (R2)            │   │ [ Request changes ]   [ Approve ✓ ]   │
│ Invoices: 1 due · EGP 89,718   │   │ (sticky action bar; focus not obscured)│
└────────────────────────────────┘   └───────────────────────────────────────┘
```

- **Rules:**
  - Only published and client-visible items are shown (SOD-8).
  - The decision is bound to the version.
  - "Request changes" requires a comment.
  - The language toggle changes the UI and preferred notification language.
  - Agency branding appears (logo plus an accessible accent, DESIGN_SYSTEM §9).
- **Data:** `/portal/home`, `/portal/approvals/:id`, ⚙ `/portal/approvals/:id/decide`.
- **Acceptance:** J7, approval in ≤ 1 minute on mobile (U5); a contract test that no internal field appears in the payload.

### S-02 Onboarding wizard

- **Steps** (each resumable): organization, legal entity, template pack, import, team invites, integrations, then review.
- **Import step:**
  - Upload a CSV, or connect a legacy Northstar file.
  - The mapping preview shows column matches.
  - Validation runs, with per-row errors. All-or-nothing batches.
  - A reconciliation summary shows counts and totals.
- **Template pack step:** previews the services, project templates, KPIs and workflows that will be copied. Everything is editable later.
- **Acceptance:** J1 wizard in ≤ 30 minutes, excluding data preparation.

## 3. Cross-screen acceptance checklist (applies to every screen)

1. All five standard states are implemented and visible in stories.
2. Arabic and English, light and dark, desktop and mobile visual baselines exist. The RTL mirroring is correct, and numbers and codes are isolated.
3. Keyboard-only completion of the screen's primary task; no focus obscured; targets ≥ 24 px.
4. No data appears that the role lacks; masked fields show the restricted state.
5. Every number is formatted through i18n formatters, shows its currency where it is money, and drills down where it is an aggregate.
6. List screens have no unbounded fetch; cursor pagination is used; the URL holds the filters.
7. Destructive or irreversible actions use the correct confirmation level (Confirm, TypedConfirm, step-up).
8. Performance budget for the route chunk is met (FRONTEND_ARCHITECTURE §10).
