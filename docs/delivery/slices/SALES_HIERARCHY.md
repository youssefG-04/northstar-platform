# Sales hierarchy and permissions (complete, pending review)

**Request (2 Dec 2026):** a professional four-level sales organization (Sales Director → Sales Managers → Team Leaders → Sales Representatives), based on market research and enforced by the API.

- **Research:** [SALES_HIERARCHY_RESEARCH.md](../../research/SALES_HIERARCHY_RESEARCH.md)
- **Decision:** [ADR-0029](../../adr/ADR-0029-sales-hierarchy-and-hierarchical-scopes.md)

## Decisions taken with the user

Each was the recommended option:

1. **Build scope:** build the hierarchy and apply it to clients and contacts now. Leads, deals, activities, targets and dashboards reuse it in S1.3.
2. **Sales Director is privileged:** only an Owner grants it (SOD-2), and MFA is mandatory.
3. **Export is a separate permission:** Representatives cannot export.
4. **Unassigned records:** the Director sees records whose owner is outside every sales unit.

## Final permission matrix (the four sales roles)

| Capability | Sales Director | Sales Manager | Team Leader | Sales Rep |
| --- | --- | --- | --- | --- |
| Clients and contacts | D | T | T | O |
| Leads, deals, activities (S1.3) | D | T | T | O |
| Reassign records | D | T | T | — |
| Export (CSV) | D | T | T | — |
| Sales structure: units, people, leaders, delegation | D | T | — | — |
| Sales targets (never one's own; S1.3) | D | T | R:T | R:O |
| Sales performance reports | R:D | R:T | R:T | R:O |
| Proposals: create / approve discount | D / D | T / T | T / — | O / — |
| Finance, people records, delivery, settings | — | — | — | — |

The full matrix, all 18 roles, is USER_ROLES_AND_PERMISSIONS §6. It is generated from the code catalogue, and a test proves the two are equal.

## Who sees which records

| Role | Records (list, detail, search, filter, export, report, write) |
| --- | --- |
| Sales Director (D) | Everything owned within the Sales department's subtree, plus unassigned records (owner in no sales unit). Nothing outside Sales |
| Sales Manager (T) | Their own records, and every record whose owning team is under a group or team they lead or deputize (several teams each) |
| Team Leader (T) | Their own records, and every record of the team they lead or deputize |
| Sales Rep (O) | Records they own |

Anything else answers **404**, including by direct ID, `filter[team_id]`, `filter[owner_id]` or search. Filters only ever narrow.

## What was built

| Area | Change |
| --- | --- |
| New `org` context (layered, contract-enforced) | Units (department, group, team; materialized paths); placements and leaderships, both effective-dated (lead, or time-boxed delegate). Commands: create, rename, move (subtree, no cycles, depth ≤ 8), archive (only when empty), place or remove a person (records follow or stay), appoint, delegate (≤ 30 days, no re-delegation), end a leadership (ending a lead also ends its delegations). Everything is audited |
| Roles and permissions | Sales Director (privileged) and Sales Team Leader. Capabilities `crm.reassign`, `crm.export`, `sales.structure`, `sales.targets`, `sales.reports`. A data migration gives existing organizations the new templates and **only** the new grants, so a tenant's own edits are never undone, and refreshes cached permissions |
| CRM | `owning_unit` stamped from the owner's home unit; T and D scope rules; reassignment rules on create, update and import; bulk reassign (all or nothing, at most 500); `GET /crm/assignees`; exports filtered by the export scope; team filter and team column; clients-by-team report (`/sales/reports/clients`) |
| Frontend | Sales organization page: the report, and the structure with every action the viewer's authority allows. Clients: Team column and filter; export only with `crm.export`; owner pickers from `/crm/assignees`. 54 new messages in English and Arabic |
| Docs | Research and sources, ADR-0029, USER_ROLES §4–§6 (roles, legend, matrix, SOD-2), DOMAIN_MODEL (Organizational Unit) |

**API:** 12 new operations (organization units, people, leaders, delegations, assignees, bulk reassign, report). They are covered automatically by the generated isolation and policy-matrix suites for all 18 roles.

## Security properties

- **One rule everywhere.** Scopes are SQL predicates evaluated on every query, the same `scope_filter` for lists, details, search, exports, reports and writes. Writes are checked **after** the change (L-2), so no reassignment, import or move can put a record outside the actor's reach.
- **Organizational changes never widen access silently.**
  - Moving a person is explicit about their records, and the old placement is closed, not overwritten (history kept).
  - Moving a team needs authority over both its old and its new place.
  - Nobody appoints the leadership of a unit they lead.
  - Ending a leadership takes effect on the next request, because no permission cache is involved.
  - Delegations expire on their own (tested with the injected clock).
- **No disclosure.** Units and records outside the caller's structure answer 404. The people directory is limited to one's own department.
- **Tenant isolation:** every new table has row-level security and composite tenant keys. A new person or unit in tenant A is invisible to every role in tenant B (generated suite).
- **A contract bug found and closed.** Two `MemberOut` schemas silently overwrote each other in the OpenAPI document, so the generated client described the company owner with the wrong shape. An architecture test now fails on any duplicate API schema name; it was proven by injecting one.

## Evidence (local, 2 Dec 2026)

| Check | Result |
| --- | --- |
| Backend | **373 passed** (PostgreSQL 17 with RLS, through PgBouncer) |
| Hierarchy suite (`test_sales_hierarchy.py`) | Visibility for every level (9 roles); direct-ID denial (5 pairs); filters and search cannot widen; Director sees nothing outside Sales; contacts follow their client; reps cannot reassign or export; team leaders reassign only inside their team (all-or-nothing, nothing disclosed); managers reassign across their teams and the stamp follows; exports equal the exporter's scope; imports cannot assign outside reach; reports aggregate only visible rows; managers shape only their own subtree; the structure screen shows each person their part; moves with records following or staying; moving a team between managers; a vacancy stays visible to the manager; delegation expiry and no re-delegation; ending a lead ends its delegations; archive refused while in use; the people directory stays in one's department; Sales Director is privileged (SOD-2) |
| Org domain | Tree shapes, cycles, depth, 30-day delegation limit |
| Generated suites | Isolation and policy matrix over every route, including the 12 new ones, for all 18 roles; code matrix = document matrix |
| Import contracts | 11 kept: CRM and org layers, pure domains, only public interfaces across contexts |
| Frontend | Lint, types, unit tests; translations 272 keys, 0 problems; initial bundle **212.8 KB** (budget 250; the sales page is lazy) |
| Playwright | **76 passed** per platform (macOS, and the Linux image CI uses), 4 skipped by design. New: sales page in EN/AR × light/dark × desktop/mobile with axe and baselines; team filter; a representative's narrow view; an admin building a department and team and placing a representative |
| Semgrep, audit | 0 findings in 187 files; no known vulnerabilities |

## Remaining limitations

| Item | When |
| --- | --- |
| Leads, opportunities, activities, pipeline, targets and dashboards. Their permissions exist; the modules come with S1.3 and only need to register the same O/T/D/C rules | S1.3 |
| Record-level sharing (one record to one person, Salesforce manual sharing) for exceptions | When a use case asks for it |
| Export approvals above a threshold (HubSpot) | Proposal: with the R1 audit and approval engine |
| Historical attribution of *won* deals to the team at closing time (the stamp covers current ownership) | With deals in S1.3 |
| Bulk-reassign UI (the API exists) | With the first list that needs bulk actions |
| Native-speaker review of the new Arabic strings | Before release |

## For your approval

- **Account manager assignment:** a person with `crm.reassign` may make any active staff member a client's account manager, which gives that person scope-C access to that client. This is how the existing Account Manager role works. The alternative is to limit it to the actor's own teams.
- **Executives and Operations Managers** keep organization-wide **read** of clients and reports, as before. They have no export and no structure rights.
