# Legacy project audit — Phase One (Gate 1)

Date: 29 November 2026 · Revision audited: `cef38a0` (branch `dark-ui`, clean tree) · Scope: whole repository, both bundled databases (opened read-only), test suite executed.

Companion documents in this folder:
[Feature inventory](EXISTING_FEATURE_INVENTORY.md) · [Database analysis](EXISTING_DATABASE_ANALYSIS.md) · [Business workflows](LEGACY_BUSINESS_WORKFLOWS.md) · [Technical debt](TECHNICAL_DEBT_REPORT.md) · [Reusable components](REUSABLE_COMPONENTS_ANALYSIS.md)

Evidence labels used throughout:

- **Verified** — read in source or observed by running code or queries.
- **Assumption** — plausible, but not proven from the repository.
- **Recommendation** — a judgement for the Gate 1 decision.

---

## 0. The brief's premise is wrong, and this changes the plan

The master prompt describes "the existing Odoo implementation". **Verified: there is no Odoo code, module, manifest, dependency or reference anywhere in this repository.** (`grep -ri odoo` returns nothing outside `.git` and `node_modules`.)

What exists is a custom application named **Northstar**:

- Python standard-library HTTP server, SQLite, and vanilla JavaScript ES modules.
- No web framework and no ORM.
- It is already independent of Odoo.

Consequences:

1. The goal of "removing the Odoo runtime dependency" is already met. The real question for Gate 4 is different: can this custom codebase become a multi-tenant SaaS product, or should it be rebuilt using itself as the executable specification?
2. Odoo-specific migration work (ORM models, `ir.*` tables, addons) does not apply. The migration concerns are this SQLite schema.
3. If an Odoo system exists elsewhere (for example a production ERP the agency uses), it is **not in this repository** and must be provided before Phase Nine. **Assumption to confirm:** no such system exists.

## 1. What the project currently is

**Verified.** Northstar is a single-company "company operating system" for one creative and digital-marketing agency. The default company name is *Northstar Studio*, the currency EGP and the timezone Africa/Cairo. It covers:

- **HR:** employees, attendance, leave, payroll preparation, recruitment, onboarding and offboarding, KPIs, evaluations, training, surveys and confidential cases.
- **CRM:** companies, contacts, leads, deals, quotations and client contracts.
- **Delivery:** projects, tasks, deliverables, campaigns and time records.
- **Light finance:** invoices, receipts, project costs, and newly added vendor bills and expense claims.
- **A permission-scoped AI layer:** advisor, tools, automations, document intake and planner.

| Fact | Value | Evidence |
| --- | --- | --- |
| Age / history | 17 days, 11 commits (12–28 Nov 2026), very large commits | `git log` |
| Source size | ≈1.27 MB tracked code in 112 files. Lines are dense: 200 lines exceed 400 characters, and `frontend/app.js` is 15.8 KB on 31 lines | `wc -c`, `awk` |
| Backend | 29 Python modules; `ThreadingHTTPServer`; hand-written if-chain router in server.py (legacy repo HR-PLatform `backend/server.py`) and platform_api.py (legacy repo HR-PLatform `backend/platform_api.py`) | read |
| Database | SQLite (WAL, foreign keys on), 15 additive SQL migrations, **112 tables**; automatic file backup before each migration | db.py (legacy repo HR-PLatform `backend/db.py`), migrations/ (legacy repo HR-PLatform `backend/migrations`) |
| Frontend | Single-page app with no framework or build step; HTML template strings + `innerHTML` with an `esc()` helper; English/Arabic (RTL) dictionary | [frontend/](../../frontend/) |
| Runtime deps | `pypdf`, `reportlab`, `arabic-reshaper`, `python-bidi` (vendored in `.vendor/`); dev-only Playwright | `requirements.txt` (legacy repo HR-PLatform) |
| Deployment | Local development server only. **No Dockerfile, CI pipeline, reverse-proxy config or production server.** The project's own docs say so | SECURITY_AND_LIMITATIONS.md (legacy repo HR-PLatform `docs/SECURITY_AND_LIMITATIONS.md`) §5 |
| Tests | **164 unit/integration tests: executed in this audit, 162 passed, 2 skipped** (Python 3.13.5, 20.7 s). 29 Playwright specs (not re-run in this audit; last recorded run 24 Nov 2026: 40 passed / 2 failed. Both failures fail on the earlier `5c1f3b8` too) | executed |
| Data | **Only fictional data.** `data/hr.sqlite3` holds 12 `@demo.local` users, all still using the published demo password, and no CRM, project or finance records. `data/northstar-demo-company.sqlite3` is a 50-employee fictional company at schema v11 (four versions behind) | read-only queries |

Where the code went:

| Area | Approx. size | Modules |
| --- | --- | --- |
| Intelligence layer (added 24–28 Nov) | ≈300 KB | `ai`, `ai_tools`, `automation`, `documents`, `planner`, `evaluations`, `dashboards` |
| HR core | ≈113 KB | `service`, `workflows`, `insights`, `people_policy`, `catalog` |
| Commercial core | ≈77 KB | `business`, `business_catalog`, `access`, `work_access` |
| Platform / transport | ≈64 KB | `server`, `db`, `platform_api`, `platform_setup`, `storage` |
| Reporting / PDF | ≈40 KB | `report_*`, `reporting`, `system_reports` |
| Demo seeding | ≈53 KB | `demo_company` |

**The newest and largest layer (AI) sits on the oldest and weakest foundation** (transport, identity, data access). That ordering is the central architectural problem.

## 2. What actually works

**Verified** by the executed tests plus source reading. Details are in the [feature inventory](EXISTING_FEATURE_INVENTORY.md) and the [workflow map](LEGACY_BUSINESS_WORKFLOWS.md).

- **Authentication basics:**
  - Salted PBKDF2-SHA256 passwords at 260k iterations.
  - Random session tokens stored hashed, in HttpOnly SameSite=Strict cookies with a 12-hour expiry.
  - Same-origin and JSON content-type checks on writes, login throttling, a strict CSP and a static-file allowlist.
- **Record-level scoping** enforced server-side for every list and detail call: `scope_ids`, `business.records`, `project_ids`.
- **HR workflows:**
  - Multi-step leave approval chains with balance checks.
  - Attendance with HR absence review and audited corrections.
  - Payroll simulate → prepare → approve, with an immutable approved snapshot and pending-decision guards.
  - Recruitment → hire → onboarding checklist.
  - Resignation and termination with documented approvals.
  - Anonymous complaints with token follow-up, and surveys with small-group suppression.
- **Commercial workflows:**
  - Lead → company/contact/deal conversion with duplicate checks.
  - Quotation versions with internal approval and client acceptance.
  - Won deal → draft contract → approved contract → project.
  - Approved financial terms are frozen.
  - Invoices require an approved contract; receipts are allocated to an invoice and cannot exceed its balance.
- **Delivery:**
  - Team-first task assignment.
  - Dependency cycle detection.
  - Deliverable review by a different person.
  - Time records that roll up into task actual hours.
  - A project cannot close until its tasks, deliverables and milestones are complete.
- **Evaluation governance:** leader-only KPIs, no self-evaluation, independent approval, appeal and reevaluation versioning.
- **PDF reports** with Arabic shaping.
- **Generic audit log:** before/after values, with secret fields removed.
- **AI layer:**
  - Scoped read tools.
  - Write actions only as proposals, which the user confirms.
  - Idempotent automations.
  - Document intake with human review.

  None of this has been verified against a live AI provider (no credentials).

## 3. What is incomplete

**Verified absent or partial:**

- **Multi-tenancy:** no organization concept anywhere in 112 tables.
- **Client portal:** `users.employee_id` is `NOT NULL UNIQUE`, so a non-employee cannot even have an account.
- **Identity basics:** no self-service password change, no password reset, no MFA or SSO, no invitations.
- **Accounting depth:**
  - No invoice line items, no tax, no credit notes.
  - No ledger or chart of accounts.
  - Bank reconciliation is not implemented.
  - Vendor bills have no payment.
- **Agency billing models:** no retainers or recurring billing, no rate cards or billable vs non-billable time, no timesheet approval.
- **Planning:** no resource scheduling calendar; no budget burn by hours.
- **Integrations:** no email or calendar sync, no ad-platform integration, no outbound email or push notifications.
- **API and data lifecycle:** no public API or webhooks, and no deletion or data-erasure path (the server has no `DELETE` method).
- **Platform:** no subscription or entitlement management, no production deployment, no Arabic strings for the AI-layer screens, no OCR without Tesseract.

## 4. What is technically wrong

The top issues are summarized here. The full ranked list is in the [technical debt report](TECHNICAL_DEBT_REPORT.md).

1. **One company's structure is hard-coded and re-seeded on every start.**
   - platform_setup.py:20-26 (legacy repo HR-PLatform `backend/platform_setup.py:20-26`) inserts one agency's departments ("Reel Making", "Camera Operators"…), the sales teams "Sales Atlas"/"Sales Horizon", 14 positions with KPI templates and report templates into *any* database on every startup.
   - It also silently rewrites `teams.leader_id`.
   - This is incompatible with any second customer.
2. **"Configurable" policy that is actually fixed.**
   - The settings screen stores start hour, end hour, grace and absence deduction.
   - But workflows.py:200-207 (legacy repo HR-PLatform `backend/workflows.py:200-207`) rejects any value other than 09:00–18:00, 15 minutes and 4 days.
   - And service.py:459-460 (legacy repo HR-PLatform `backend/service.py:459-460`), 517 (legacy repo HR-PLatform `backend/service.py:517`) and 527 (legacy repo HR-PLatform `backend/service.py:527`) hard-code 09:00, 11:00 and 18:00 anyway.
3. **Authorization works by loading whole tables and filtering in Python.**
   - service.py:133 (legacy repo HR-PLatform `backend/service.py:133`) and business.py:59 (legacy repo HR-PLatform `backend/business.py:59`) load every row of a table, then filter.
   - Combined with per-row lookups, this is O(rows × queries).
   - **Measured** on a migrated copy of the 50-employee demo database: the HR dashboard ran **18,612 SQL statements (230 ms)**; the owner dashboard ran 4,122.
   - Cost grows linearly with headcount × days of history, and there is no pagination anywhere.
   - `/api/bootstrap` sends every business record the user may see on each page load (platform_api.py:24 (legacy repo HR-PLatform `backend/platform_api.py:24`)).
4. **The permission model is hard-coded role strings scattered across ~15 modules**, one role per user.
   - The `roles` / `permissions` / `role_permissions` tables exist but are consulted in only two places.
   - Changing what a role may do requires a code change.
5. **Separation of duties is broken in identity management.**
   - HR can provision a new account with *any* role, including `owner`, using a password HR chooses (workflows.py:226-236 (legacy repo HR-PLatform `backend/workflows.py:226-236`)).
   - So one HR user can create an owner account and approve their own termination proposals or see all contracts.
   - Users cannot change the password HR set for them.
6. **Commercial permission flaw:** any sales employee may edit the service catalog and its prices (access.py:70 (legacy repo HR-PLatform `backend/access.py:70`) together with `services.manage` including `sales` in business_catalog.py (legacy repo HR-PLatform `backend/business_catalog.py`)).
7. **Local assumptions in code:**
   - EGP is hard-coded in lead conversion (business.py:320 (legacy repo HR-PLatform `backend/business.py:320`)).
   - Leave cannot span calendar years (service.py:327 (legacy repo HR-PLatform `backend/service.py:327`)).
   - Session expiry uses the server's local time.
   - Dates are stored as text with no timezone.
8. **Not operable as a service:**
   - Development HTTP server and an in-process scheduler thread.
   - The login throttle lives in memory per process.
   - Expired sessions are never purged.
   - Files live on local disk with no malware scan.
   - Migration backups accumulate without limit (75 MB in `data/backups`), and 17 stale e2e databases remain in `data/`.
9. **Maintainability:** very long lines, minified-style frontend, a hand-written if-chain router and no type hints. Business rules are interleaved with transport and SQL, which makes safe change expensive.

## 5. What should be retained

**Recommendation.** The full analysis is in [reusable components](REUSABLE_COMPONENTS_ANALYSIS.md).

Retain **the domain knowledge, not the platform**:

- The business invariants encoded in `business.validate_values`, `service.decide_leave`, `payroll_action`, `people_policy`, `evaluations` and `ai_tools.propose`.
- The 164 tests and the workflow specs, reused as acceptance criteria.
- The privacy designs: anonymous cases, survey suppression, salary-derived cost suppression, and audit field scrubbing.
- The approval-and-confirmation pattern for AI writes.
- The profession-specific report and KPI templates and the delivery workflow field definitions, as **tenant-configurable seed packs**, not hard-coded data.
- The Arabic PDF pipeline.
- The backup-before-migrate discipline.

## 6. What should be rebuilt

**Recommendation.** The final decision belongs to Gate 4.

Rebuild:

- The transport, routing and API layer.
- Data access: query-level scoping, pagination, PostgreSQL.
- Identity and the permission model (RBAC plus record policies, with tenant isolation).
- The frontend application shell and components.
- Background jobs.
- File storage.
- The dashboard and analytics query layer.

Each domain module should be **ported with its tests as the specification**, not copied. The functions depend on `sqlite3` rows, role strings and whole-table filtering, so the code is reference material, not reusable code.

## 7. What is missing

These are missing for the stated goal, a multi-tenant agency management SaaS. Market validation of each item is Phase Two work.

- **Tenancy and commercial platform:** tenants, subscriptions, entitlements, onboarding and tenant data export.
- **Client portal:** approvals, deliverable review and reports for clients.
- **Resource planning:** scheduling calendar, capacity by role, holidays per region.
- **Billing:**
  - Timesheets with approval and billable rates.
  - Rate cards, retainers and recurring invoices.
  - Budgets with burn tracking.
- **Finance:**
  - Invoice lines, taxes (including Egyptian e-invoicing if Egyptian customers are targeted) and credit notes.
  - Payments and reconciliation; accounting export or integration.
- **Procurement:** purchase orders.
- **Proposals:** proposal documents with e-signature.
- **Integrations and API:**
  - Email and calendar sync; Slack, Google and Meta ads.
  - A public API and webhooks.
- **Notifications:** email and push.
- **Mobile:** a mobile-friendly time and approval flow.

## 8. Major risks

| # | Risk | Likelihood / impact | Note |
| --- | --- | --- | --- |
| R1 | Planning against a non-existent Odoo legacy | High / High | The brief must be corrected before Phases 2–5 |
| R2 | Rebuild loses business rules that live only in code | High / High | Mitigation: turn the rules into a catalogued, test-backed specification before rewriting (see the workflow map) |
| R3 | No real users or data: rules are tuned to one fictional company, and several policies are Egypt- and agency-specific (4-day absence deduction, fixed hours) | High / High | Product-market validation is needed. Policies must become tenant configuration |
| R4 | Identity / separation-of-duties weaknesses carried into SaaS | Medium / Critical | Fix in the new identity design. Do not port the role-string checks |
| R5 | Performance cliff from whole-table authorization | Certain at scale / High | Measured N+1; must be re-architected, not optimized in place |
| R6 | AI scope creep on a weak foundation (300 KB of AI code, zero live-provider verification) | Medium / High | Freeze AI expansion until the platform is ready; verify with a real provider |
| R7 | Knowledge concentration: 17-day build, giant commits, dense code | High / Medium | The docs are good; keep the audit set current |
| R8 | Compliance: payroll statutory rules, tax and e-invoicing, data protection (Egypt PDPL / GDPR for foreign clients) | Medium / High | None implemented. Needs legal input per target market |

## 9. Recommended next steps

1. **Correct the brief.** Replace "Odoo legacy" with "custom Northstar application (Python/SQLite)". Confirm whether any other system or production data exists outside this repository.
2. **Approve Gate 1** with these six documents, or request corrections.
3. **Freeze feature development on the legacy codebase.** Allow only security fixes.

   The three fixes to make even if Northstar is retired:

   - HR can create owner accounts.
   - Users cannot change their own passwords.
   - Sales staff can edit service prices.

   Run those only if the legacy app will be used by real people in the meantime.
4. **Start Phase Two** (competitive research) in parallel with one Phase One follow-up: a **business-rule catalogue**. This enumerates every invariant in the [workflow map](LEGACY_BUSINESS_WORKFLOWS.md) with its test, so nothing is lost in reconstruction.
5. **Product question for Gate 3:** the current product mixes HR-suite depth (payroll, complaints, surveys, terminations) with agency operations. Agency-management competitors typically centre on clients, projects, time, budgets and billing, and integrate with HR and payroll rather than replace it. Decide deliberately whether full HR and payroll stays in scope; it multiplies compliance burden per country.
6. **Do not choose the stack yet.** One preliminary observation for Gate 4 only: the domain logic is Python, so a Python backend lowers porting risk. This alone does not decide the stack.
