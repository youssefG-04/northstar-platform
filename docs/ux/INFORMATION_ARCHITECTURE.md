# Information architecture

The navigation is organized around the **agency's objects and the lifecycle**:

- **Clients** (sell and serve);
- **Work** (deliver);
- **Time and people** (capacity);
- **Money** (bill and collect);
- **Insights**.

It is not organized by back-office modules. The legacy organized by modules (HR, business, intelligence), which forced users to know where data lives.

## 1. Global structure (staff app)

```
┌───────────── Top bar ─────────────────────────────────────────────────────────┐
│ [Org switcher]  [Search / ⌘K command palette]      [+ Create] [Approvals •3] [🔔] [AI] [Me] │
├────────── Sidebar (collapsible; mirrors in RTL) ──┬─────────── Content ────────┤
│ Home                                              │ Page header: title, status,│
│ My work                                           │ primary action, tabs       │
│ ── Clients ──                                     │                            │
│   Clients (companies)                             │                            │
│   Pipeline (opportunities)                        │                            │
│   Proposals · Agreements                          │                            │
│ ── Work ──                                        │                            │
│   Projects                                        │                            │
│   Tasks                                           │                            │
│   Deliverables & approvals                        │                            │
│ ── Capacity ──                                    │                            │
│   Schedule (resource planner)                     │                            │
│   Time & timesheets                               │                            │
│   People · Leave                                  │                            │
│ ── Money ──                                       │                            │
│   Invoices · Invoice runs                         │                            │
│   Payments · Expenses                             │                            │
│ ── Insights ──                                    │                            │
│   Dashboards · Reports · Client results           │                            │
│ ───────────                                       │                            │
│ Settings                                          │                            │
└───────────────────────────────────────────────────┴────────────────────────────┘
```

- **Items appear only if the membership has the capability** (`/me` capabilities, FRONTEND_ARCHITECTURE §6). Empty groups are hidden.
- **Maximum depth is two levels** (group → section). Deeper structure lives inside pages as tabs and filters.
- **Clients is the hub.** Most journeys start from a client. The Client 360 page (SCREEN_SPECIFICATIONS S-20) links to every related object.

## 2. Navigation by role (default visibility)

| Section | Owner/Exec | Ops | Sales Mgr/Rep | Acct Mgr | PM | Lead/Head | Member | Finance | HR | Admin |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Home (role variant) | Owner home | Ops home | Sales home | AM home | PM home | Team home | My-work home | Finance home | HR home | Admin home |
| My work | — | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | — |
| Clients, Pipeline | ✓ | ✓ (read) | ✓ | ✓ | ✓ (read) | — | — | ✓ (read) | — | ✓ (config) |
| Proposals, Agreements | ✓ | ✓ (read) | ✓ | ✓ | ✓ (read) | — | — | ✓ | — | — |
| Projects, Tasks | ✓ | ✓ | — | ✓ | ✓ | ✓ | ✓ (assigned) | ✓ (read) | — | — |
| Deliverables & approvals | ✓ | ✓ | — | ✓ | ✓ | ✓ | ✓ | — | — | — |
| Schedule | ✓ | ✓ | ✓ (read) | ✓ (read) | ✓ | ✓ | own | — | ✓ (read) | — |
| Time & timesheets | — | ✓ | own | own | ✓ | ✓ | own | ✓ (read) | — | — |
| People, Leave | ✓ (read) | ✓ (read) | own leave | own leave | own leave | ✓ | own | own leave | ✓ | — |
| Invoices, Payments | ✓ | — | — | ✓ (read, own clients) | ✓ (read, own projects) | — | — | ✓ | — | — |
| Expenses | own + approve | own + approve | own | own | own + approve | own + approve | own | ✓ | own | own |
| Insights | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ (team) | — | ✓ | ✓ | — |
| Settings | ✓ | partial | partial | — | — | — | — | finance settings | HR settings | ✓ |

This mirrors USER_ROLES_AND_PERMISSIONS §6. The server remains authoritative.

## 3. Page types (every screen is one of these)

| Type | Anatomy | Examples |
| --- | --- | --- |
| **Index (list)** | Header (title, count, primary create) → filter bar with saved views → view switcher (list, board, timeline, calendar where relevant) → data grid → bulk-action bar | Clients, Projects, Tasks, Invoices |
| **Record (object page)** | Header (identity, status, key facts, primary action, overflow) → **Next action** strip → tabs (Overview, Work, Money, Activity, Files…) → side panel (associations, owners, dates) → activity timeline | Client 360, Opportunity, Agreement, Project, Invoice, Person |
| **Builder / editor** | Two-pane: editor on one side, live preview or summary on the other (sticky totals, validation) | Proposal builder, Invoice draft, Client report editor |
| **Planner** | Time grid with rows (people or roles) and columns (weeks or days); side drawer for details; keyboard and single-pointer alternatives to drag | Schedule, Timesheet week, Project timeline |
| **Inbox** | Grouped list of actionable items; detail on the side; batch actions | Approvals, Notifications, Invoice-run exceptions |
| **Dashboard** | Date range and comparison at top → KPI tiles → charts (each with a table view) → drill-down lists | Role homes, Insights |
| **Settings** | Left settings nav → forms with effective-date versioning where relevant → audit link | Organization, Legal entities, Policies, Roles, Integrations |
| **Wizard** | Stepper, at most 6 steps; resumable; summary review step | Tenant onboarding, Import, Invoice run |

## 4. URL scheme

Readable, stable and shareable. The tenant is not in the path; it comes from the session (MULTI_TENANCY §2).

```
/home
/my-work
/clients                    /clients/:companyId[/overview|work|money|results|activity|files]
/pipeline                   /opportunities/:id
/proposals/:id[/edit]       /agreements/:id[/versions/:v]   /change-orders/:id
/projects                   /projects/:id[/overview|tasks|timeline|budget|team|deliverables|files]
/tasks?view=list|board|calendar&filter[...]
/deliverables/:id
/schedule?from=2026-12-01&group=role
/time/week/:isoWeek         /timesheets/approvals
/people/:id                 /leave
/invoices  /invoices/:id    /invoice-runs/:id   /payments   /expenses
/insights/:dashboard        /reports/:id
/approvals?type=...
/settings/:section
```

Filters, sort and view live in the query string (FRONTEND_ARCHITECTURE §3), so every view is linkable and the back button works.

## 5. Global functions

| Function | Behaviour |
| --- | --- |
| **Command palette** (⌘K / Ctrl+K) | Search records (scoped by permission; Arabic normalization), jump to pages, run actions ("Log time", "New proposal for …", "Approve timesheets"), recent items. Arabic and English queries both match, using bilingual names |
| **+ Create** | Context-aware menu: the current client or project is pre-filled |
| **Approvals** | Unified inbox across leave, timesheets, expenses, discounts, agreements, invoice thresholds and development plans. The badge counts items due |
| **Notifications** | Mentions, assignments, status changes, alerts (budget, retainer, e-invoice rejection). Grouped and digestible |
| **AI panel** | Opens beside any page with the page context (record type and ID). Answers cite sources; proposals appear as cards |
| **Org switcher** | Lists memberships; switching clears caches; a tenant in another cell redirects |
| **Me** | Profile, language (العربية / English), digits style, theme (light, dark, system), notifications, security (MFA, sessions) |

## 6. Client portal IA

```
Top bar: [Agency logo + client name]  [Language]  [Me]
Nav (bottom tabs on mobile, side on desktop):
  Home         — pending approvals, latest results, open invoices, recent updates
  Approvals    — list → detail (asset viewer, approve / request changes, comments)
  Results      — published dashboards & monthly reports
  Invoices     — list → detail (PDF, status, pay link R3)
  Requests     — submit brief / issue → status
```

- Five sections, never more. No internal vocabulary: "Deliverable for approval", not "Deliverable v3 internal review".
- Branding is limited to the agency's logo and accent colour, constrained to accessible contrast (DESIGN_SYSTEM §9).

## 7. Mobile IA (PWA, staff)

- Bottom tab bar: **Home · My work · Time · Approvals · More**.
- Supported fully on mobile: time entry and timer, timesheet submit, approvals (all types), leave request, task status updates, comments, and client-portal approvals.
- Read-only on mobile: dashboards, client view, invoices.
- Desktop-only, with a notice that explains why: complex builders (proposal builder, invoice run review, scheduler editing).

## 8. Naming and labels (bilingual glossary excerpt)

| Concept | English UI label | Arabic UI label | Avoid |
| --- | --- | --- | --- |
| Company with an agreement | Client | العميل | "Account" (ambiguous with accounting) |
| Opportunity | Opportunity | فرصة بيع | "Deal" in UI (internal synonym only) |
| Proposal (quote) | Proposal | عرض سعر | — |
| Agreement | Agreement | اتفاقية | "Contract" (clashes with employment contracts; legacy confusion) |
| Change order | Change order | أمر تغيير | — |
| Retainer allowance | Monthly allowance | الرصيد الشهري المتفق عليه | — |
| Booking | Booking | حجز موارد | — |
| Timesheet | Timesheet | سجل ساعات العمل | — |
| Deliverable | Deliverable | المُخرَج | — |
| Margin | Margin | هامش الربح | "Profit" when it is not profit |
| Media spend | Client media spend | إنفاق إعلاني للعميل | Mixing it with agency revenue |

The full glossary is maintained with the ICU catalogues. Arabic labels are reviewed by a professional translator and a domain reviewer (ADR-0020).
