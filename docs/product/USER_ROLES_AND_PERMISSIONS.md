# User roles and permissions

This is the product-level access model. Its technical enforcement (policy engine, tenant isolation) is designed in Phase Five, in SECURITY_ARCHITECTURE.md and MULTI_TENANCY_DESIGN.md (both to come).

It replaces the legacy's hard-coded single-role checks (Gate 1 findings TD-04, TD-06, TD-07 and TD-08).

## 1. Model

```
Identity (person, global login)
  └─ Membership (one per organization; type = Staff | Contractor | Client)
       ├─ Role templates (1..n)  →  Permissions (action on resource type)
       ├─ Scopes                 →  which records: Own | Assigned | Team | Department | Project | Client account | Legal entity | Organization
       └─ Sensitive-data classes →  extra grants needed to see protected fields
Platform Operator (vendor staff) lives OUTSIDE tenants; tenant data access only via break-glass grant.
```

- **Permission** = `resource.action`, for example `invoice.issue` or `timesheet.approve`. Templates bundle permissions. Tenants may clone and edit templates within the guardrails in §5.
- **Scope** limits which records a permission applies to. It is evaluated server-side on every query, never by filtering after loading.
- **Multiple roles** per membership are allowed; the effective rights are the union, **except** that separation-of-duties invariants (§4) always apply.
- **Job titles** (Designer, Media Buyer, Developer…) are **attributes**, not roles. They drive skills, rate cards and templates.

## 2. Sensitive-data classes

| Class | Contents | Default holders |
| --- | --- | --- |
| `COMP` (compensation) | Salaries, individual cost rates derived from pay, bonuses, payroll export | Owner, HR Manager, Finance Manager |
| `PERS` (personal) | Phone, address, national ID, emergency contacts, personal documents | HR Manager; the person themselves |
| `HLTH` (health) | Sick-leave notes and medical documents | HR Manager only; the person themselves |
| `PERF` (performance) | Unpublished evaluations, KPI drafts, appeal content | Evaluation participants per rules (§4 SOD-4), HR Manager |
| `COST` (internal economics) | Role cost rates, project cost, margins, profitability | Owner, Executive, Finance, Operations Manager. Project Manager and Account Manager **for their own scope** (configurable) |

**Design rule:** project and client costing uses **role-based standard cost rates** set by Finance, never individual pay. So `COST` never reveals `COMP`. This generalizes the legacy's suppression of salary-derived costs for small teams.

## 3. Role templates (defaults)

The brief's candidate roles map as follows:

- *Super Admin* becomes the **Platform Operator**.
- *Agency Manager* becomes the **Executive**.
- *Marketing Specialist / Designer / Developer / Employee* become the **Team Member** (job title as attribute).
- *External Client* becomes the **Client User**.

Added: Agency Admin, Department Head, Team Lead, Finance Staff and Contractor. Added on 2 Dec 2026 for the four-level sales organization: Sales Director and Sales Team Leader ([research and design](../research/SALES_HIERARCHY_RESEARCH.md), ADR-0029).

| Role | Purpose | Member type |
| --- | --- | --- |
| Organization Owner | Legal and commercial owner of the tenant: subscription, ownership, security policy, privileged grants | Staff |
| Agency Admin | Configuration: users, templates, catalogue, integrations. **No** sensitive classes by default | Staff |
| Executive | Company-wide read of business performance, including `COST` | Staff |
| Operations Manager | Resourcing, schedules, timesheet oversight, delivery health | Staff |
| Sales Director | **Privileged.** The whole Sales Department: every sales unit, team and representative, their clients, leads, deals and performance; the sales structure; unassigned sales records. Nothing outside Sales | Staff |
| Sales Manager | The sales units (groups or teams) they lead: pipeline, proposal approval, targets, team structure | Staff |
| Sales Team Leader | The sales team they lead: clients, leads, deals, reassignment within the team, team performance | Staff |
| Sales Representative | Own leads, deals and proposals | Staff |
| Account Manager | Assigned client accounts: retainers, change orders, portal, client reports | Staff |
| Project Manager | Assigned projects: plan, tasks, budget, deliverables | Staff |
| Department Head | People and work of a department: approvals, evaluation approval | Staff |
| Team Lead | People and work of a team: assignment, KPIs, writes evaluations | Staff |
| Team Member | Own work, time, leave, deliverables | Staff |
| Finance Manager | Billing, tax, payments, credit notes, expenses, accounting sync | Staff |
| Finance Staff | Draft invoices, record receipts, process expenses | Staff |
| HR Manager | People records, leave policies, evaluation cycles, development, payroll export | Staff |
| Contractor | Assigned projects' tasks and time only | Contractor |
| Client User | Portal: approvals, published results and reports, invoices, requests, for their client account | Client |
| Platform Operator | Run the service; no tenant data without break-glass | Vendor (outside the tenant) |

## 4. Separation-of-duties invariants (cannot be disabled by tenants)

| ID | Rule | Origin |
| --- | --- | --- |
| SOD-1 | No self-approval: own leave, timesheet, expense, discount, deliverable review, evaluation, role or permission change | Legacy A-8, D-5, D-6 |
| SOD-2 | **Privileged grants.** Only an Organization Owner may grant Owner, Agency Admin, Finance Manager, HR Manager or Sales Director. Every privileged grant notifies all Owners. When the organization has two or more Owners, a second Owner must confirm | Fixes legacy TD-04 |
| SOD-3 | Nobody can grant a permission or class they do not hold. Agency Admin manages users but cannot grant `COMP`, `HLTH` or `PERF` | Fixes TD-04 |
| SOD-4 | **Evaluations.** The writer is the subject's assigned Team Lead (or the configured evaluator). The approver is a different person, outside the subject's reporting line below the writer. Never the subject. Never someone the subject manages. Appeals go to a reviewer independent of both writer and approver. Reevaluation creates a new version and preserves the original | Legacy E-1…E-7 and the user's original specification |
| SOD-5 | **Financial terms.** Approved contracts and issued invoices are immutable. Corrections need a change order or a credit note, created by Finance Manager. Tenants may set an invoice-issue approval threshold; above it, issuer ≠ approver | Legacy L-10, L-13 |
| SOD-6 | **AI and automations** act only as proposals, executed with the **confirming user's** permissions, after explicit confirmation. They never approve or decide pay, evaluations, appeals, hiring, termination, invoices, payments or credit notes | Legacy E-8 and the AI proposal pattern |
| SOD-7 | **Platform Operator access.** The tenant grants it (an Owner or Admin approves), time-boxed (≤ 72 h), read-only by default, scoped. Every read is audited and visible to the tenant | New |
| SOD-8 | **Client users** see only their own client account, and only items explicitly published to the portal. Never `COST`, `COMP`, `PERS`, `PERF` or `HLTH` data, internal comments, or other clients | New |
| SOD-9 | Ownership transfer requires the current Owner plus re-authentication. The last Owner cannot leave or demote themselves | New |

## 5. Template customization guardrails

- Tenants may clone a template, rename it, add or remove ordinary permissions, and narrow scopes.
- Sensitive classes and the permissions marked **privileged** can be added only by an Owner (SOD-2).
- Privileged permissions: `org.billing`, `org.security`, `role.grant_privileged`, `invoice.credit_note`, `data.export_org`, `compensation.*`, `evaluation.publish`.
- SOD invariants cannot be changed by any template.
- Every template change is audited, with a before/after diff.

## 6. Default permission matrix

Scope codes:

| Code | Scope |
| --- | --- |
| **A** | Whole organization |
| **D** | The department the member leads, and every unit below it. For sales records it also covers **unassigned** records (owner in no sales unit) |
| **T** | The units (groups or teams) the member leads or is a current delegate for, and every unit below them; always including the member's own records |
| **P** | Assigned projects |
| **C** | Assigned client accounts |
| **O** | Own records |
| **R** | Read-only (combined with a scope) |
| **—** | None |

`+cls` means the class is granted by default.

| Capability | Owner | Admin | Exec | Ops Mgr | Sales Dir | Sales Mgr | Sales TL | Sales Rep | Acct Mgr | PM | Dept Head | Team Lead | Member | Fin Mgr | Fin Staff | HR Mgr | Contractor | Client |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Organization settings, security, subscription | A | A (no billing) | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| Users and ordinary roles | A | A | — | — | — | — | — | — | — | — | — | — | — | — | — | R:A | — | — |
| Privileged role grants (SOD-2) | A | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| Integrations | A | A | — | — | — | — | — | — | — | — | — | — | — | A (finance) | — | A (HR) | — | — |
| Leads, deals, activities | A | — | R:A | R:A | D | T | T | O | C | — | — | — | — | — | — | — | — | — |
| Companies and contacts | A | A | R:A | R:A | D | T | T | O | C | R:P | — | — | — | R:A | R:A | — | — | — |
| Sales settings: pipelines, stages, sources, custom fields | A | A | — | — | A | — | — | — | — | — | — | — | — | — | — | — | — | — |
| Reassign sales records (owner and team) | A | A | — | — | D | T | T | — | — | — | — | — | — | — | — | — | — | — |
| Export sales records (CSV) | A | A | — | — | D | T | T | — | — | — | — | — | — | — | — | — | — | — |
| Sales structure: units, members, leaders, delegation | A | A | — | — | D | T | — | — | — | — | — | — | — | — | — | — | — | — |
| Sales targets (never one's own) | A | — | R:A | — | D | T | R:T | R:O | — | — | — | — | — | — | — | — | — | — |
| Sales performance reports | R:A | — | R:A | R:A | R:D | R:T | R:T | R:O | — | — | — | — | — | — | — | — | — | — |
| Service catalogue and rate cards | A | A | R:A | R:A | R:A | R:A | R:A | R:A (prices only) | R:A | R:A | — | — | — | A | R:A | — | — | — |
| Proposals: create / approve discount | A / A | — | R | R | D / D | T / T | T / — | O / — | C / — | — | — | — | — | R:A | — | — | — | Accept (portal) |
| Contracts: draft / approve | A / A | — | R | R | D / D | T / T | T / — | O / — | C / — | R:P | — | — | — | A / A | R:A | — | — | View (portal) |
| Change orders | A | — | R | A | D | T | — | — | C | P | — | — | — | A | — | — | — | Approve (portal) |
| Projects: create and manage | A | — | R:A | A | — | — | — | — | C | P | R:D | R:T | R:P | R:A | — | — | R:P | Published items |
| Tasks: assign / work | A | — | R | A | — | — | — | — | C | P | D | T | O (work) | — | — | — | O (work) | — |
| Resource schedule | A | — | R:A | A | R:A | R:A | R:A | — | R:C | P | D | T | R:O | — | — | R:A | R:O | — |
| Time: own entry / approve timesheets | — / A | — | — | — / A | — | — | O / — | O / — | O / C | O / P | O / D | O / T | O / — | — / R:A | — | — | O / — | — |
| Legal entities, tax codes and numbering | A | — | — | — | — | — | — | — | — | — | — | — | — | A | — | — | — | — |
| Budgets, cost, margin (`COST`) | A +COST | — | A +COST | A +COST | — | — | — | — | C +COST* | P +COST* | R:D | — | — | A +COST | R:A +COST | — | — | — |
| Invoices: draft / issue / credit note | A/A/A | — | R | R | — | — | — | — | R:C | R:P | — | — | — | A/A/A | A / — / — | — | — | View and pay (portal) |
| Payments and receipts allocation | A | — | R | — | — | — | — | — | R:C | — | — | — | — | A | A | — | — | — |
| Expenses: submit / approve | O / A | O | O | O / D | O / D | O / T | O / T | O | O / C | O / P | O / D | O / T | O | O / A | O | O | O (P) / — | — |
| Client results and reports: build / publish | A | — | R:A | R:A | — | — | — | — | C / C | P / — | — | — | — | R:A | — | — | — | View published |
| Client portal approvals (request) | A | — | — | A | — | — | — | — | C | P | — | T | — | A (invoices) | — | — | — | Respond |
| Employee profiles (non-sensitive) | R:A | R:A | R:A | R:A | R:D | R:T | R:T | — | — | R:P | R:D | R:T | R:O | R:A | — | A +PERS | — | — |
| Organization structure: departments, teams, members, leaders | A | A | — | — | — | — | — | — | — | — | D | — | — | — | — | A | — | — |
| Compensation (`COMP`) | A +COMP | — | — | — | — | — | — | — | — | — | — | — | — | A +COMP | — | A +COMP | — | — |
| Leave: request / approve | — / A | O | O | O / A | O / D | O / T | O / T | O | O | O | O / D | O / T | O | O | O | O / A +HLTH | — | — |
| Evaluations: write / approve / publish / decide appeal | per SOD-4 | — | — | — | per SOD-4 | per SOD-4 | write (T) | — | — | — | approve (D) | write (T) | view own published; appeal | — | — | publish, cycles +PERF | — | — |
| Skills and development plans | R:A | — | R:A | R:A | R:D | R:T | T (propose) | O | O | O | D (approve) | T (propose) | O | — | — | A (approve) | — | — |
| Audit log | A | A (config events) | R:A (business) | — | — | — | — | — | — | — | — | — | — | R:A (finance) | — | R:A (HR) | — | — |
| Organization-wide data export | A | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — |
| AI assistant (reads limited to the user's own rights) / confirm AI proposals | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/✓ | ✓/— | — |
| Isolation test widgets (test only) | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — | — |

\* Configurable per tenant. The default is on for the user's own scope.

## 7. Platform Operator (vendor) permissions

| Area | Rights |
| --- | --- |
| Tenant lifecycle | Create or suspend tenants, change plan, entitlements and usage limits; **no** tenant record access |
| Support | Read tenant metadata (plan, usage, error rates). With a break-glass grant (SOD-7): scoped, time-boxed read access, fully audited and visible to the tenant |
| Billing | Subscription invoices to tenants (vendor's own system) |
| Security | Disable compromised accounts; force session revocation; incident response with tenant notification |

## 8. Acceptance tests (for the policy layer, Phase Ten)

1. A role × capability × scope matrix test, generated from §6, for every API endpoint.
2. Every SOD invariant has negative tests, including through AI tools and imports.
3. Cross-tenant tests: identical IDs in two tenants never leak, through the API, search, exports, AI, files or analytics.
4. Client user tests: no internal field ever appears in portal responses (response-schema allowlist).
