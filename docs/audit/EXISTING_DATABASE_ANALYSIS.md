# Existing database analysis

All facts below are **Verified** by reading the migrations (legacy repo HR-PLatform `backend/migrations`) and by read-only queries (`mode=ro`) against `data/hr.sqlite3` and `data/northstar-demo-company.sqlite3`. Nothing was written to either file.

## 1. Engine and migration mechanics

- **Engine:** SQLite with WAL journal mode and `PRAGMA foreign_keys=ON` on every connection (db.py:27-32 (legacy repo HR-PLatform `backend/db.py:27-32`)). A new connection is opened per HTTP request.
- **Migrations:** 15 forward-only SQL scripts, applied by db.py:52-71 (legacy repo HR-PLatform `backend/db.py:52-71`).
  - Each script records its number in `schema_versions`.
  - Before versions 5–15, the database file is copied to `data/backups/<name>-before-vN.sqlite3`.
  - There are no down-migrations; rollback means restoring the backup.
  - Scripts run through `executescript`, which commits implicitly, so a failure partway through a script can leave it half applied. The backup is the only recovery.
- **Startup side effects:** platform_setup.configure() (legacy repo HR-PLatform `backend/platform_setup.py`) runs after migrations on **every start**. It inserts reference data (departments, teams, positions, KPI and report templates, delivery workflows, project templates) with `INSERT OR IGNORE`, and runs an unconditional `UPDATE teams SET leader_id=…` for teams without a leader. That is data mutation outside the migration system.

## 2. Schema at a glance (v15, 112 tables)

| Domain | Tables |
| --- | --- |
| Identity & access | `users`, `sessions`, `roles`, `permissions`, `role_permissions`, `team_access`, `settings`, `schema_versions` |
| Organization | `departments`, `teams`, `positions`, `seniorities`, `career_paths` |
| Employees | `employees`, `employee_history`, `employee_skills`, `contracts`, `checklists`, `onboarding_exceptions`, `documents` |
| Time & attendance | `attendance`, `attendance_reviews`, `attendance_corrections`, `holidays`, `leave_types`, `leave_requests`, `leave_balances`, `leave_approval_steps`, `approval_history` |
| Payroll | `payroll`, `salary_components` |
| Performance | `performance_periods`, `kpis`, `kpi_templates`, `performance_notes`, `review_discussions`, `reports`, `report_templates`, `evaluations`, `evaluation_appeals` |
| Learning | `courses`, `learning_plans`, `training_attendance`, `development_plans` |
| Recruitment | `jobs`, `candidates`, `interviews` |
| Employee relations | `complaints`, `case_history`, `case_access`, `complaint_bookmarks`, `surveys`, `survey_responses`, `survey_receipts`, `monthly_survey_receipts`, `resignations`, `termination_requests`, `recognition` |
| Content | `announcements`, `articles`, `notifications`, `notification_keys` |
| CRM | `accounts`, `contacts`, `leads`, `lead_sources`, `lead_statuses`, `deals`, `pipeline_stages`, `activities`, `quotations`, `quotation_lines`, `services`, `sales_targets`, `forecast_snapshots`, `crm_custom_fields`, `custom_values`, `saved_views` |
| Contracts & delivery | `client_contracts`, `projects`, `project_templates`, `project_members`, `project_departments`, `milestones`, `project_risks`, `campaigns`, `tasks`, `task_dependencies`, `task_comments`, `deliverables`, `deliverable_reviews`, `delivery_workflows`, `time_records`, `client_feedback` |
| Finance | `invoices`, `payments`, `project_costs`, `vendor_bills`, `expense_claims`, `bank_transactions` |
| Files | `business_attachments`, `document_intake`, `document_categories` |
| AI & automation | `ai_interactions`, `ai_messages`, `ai_tool_calls`, `ai_actions`, `ai_usage`, `automations`, `automation_runs`, `recommendations` |
| Audit | `audit_logs` |

Core relationship chain:

`leads → deals → quotations → client_contracts → projects → tasks → time_records / deliverables`

- `client_contracts → invoices → payments`
- `employees` is shared by all domains: owner, assignee, reviewer and author columns all reference `employees.id`, not `users.id`.

## 3. Conventions and their consequences

| Convention | Observation | Consequence for SaaS / migration |
| --- | --- | --- |
| Keys | `INTEGER PRIMARY KEY` everywhere | IDs are guessable and collide across tenants; new IDs are needed when merging tenants |
| Tenant column | **None, in all 112 tables** | No isolation possible without redesign |
| Money | Integer minor units (`*_cents`) + 3-letter currency on deals and contracts | Good; keep it. No FX table; invoices inherit currency from the contract |
| Dates | `TEXT` ISO strings; mix of dates, naive local datetimes and `CURRENT_TIMESTAMP` (UTC) | Timezone ambiguity: `created_at` is UTC, while attendance and session times are local |
| JSON in text | 18 tables hold JSON arrays or objects in text (skills, services, breakdowns, workflow fields) | Not queryable or constrained; normalize or use JSONB |
| Timestamps | 64 of 112 tables lack `created_at`; only 3 have `updated_at` | Weak lineage; audit log is the only change history |
| Foreign keys | Declared broadly; **no `ON DELETE` clause anywhere** | Deleting a parent fails (and the API never deletes) |
| Polymorphic references | `audit_logs.record_id`, `business_attachments.record_id`, `recommendations.record_id`, `document_intake.applied_record_id`, `custom_values.record_id` with an entity-name string | No referential integrity |
| Soft links without FK | `leads.converted_deal_id`, `deals.converted_contract_id` | Integrity enforced only in code |
| CHECK constraints | 52 tables use them (ranges, enumerations, exclusivity such as `documents` employee XOR candidate) | Good domain encoding; carry these over |
| Indexes | 34 explicit indexes (13 added in v15) | Adequate at demo scale; most scoping queries are whole-table anyway |
| Identity coupling | `users.employee_id NOT NULL UNIQUE`; `users.role` is a single text column | No client, contractor or multi-role users |
| Status enumerations | Mostly free `TEXT` (validated in code; some CHECKs) | Values like `'Done'`, `'Completed'` and `'Approved'` all mean finished for tasks: an inconsistent state model |

## 4. Data inventory

| Database | Schema | Integrity | FK violations | Content |
| --- | --- | --- | --- | --- |
| `data/hr.sqlite3` (working DB, 0.9 MB) | v15 | `ok` | 0 | Legacy starter demo: 12 fictional employees and users (`@demo.local`), all 12 with the published demo password, 182 attendance rows, 72 KPIs, 36 tasks, 12 payroll rows. **All CRM, project, finance, complaint and evaluation tables are empty.** 4 of 5 sessions expired and never purged |
| `data/northstar-demo-company.sqlite3` (1.7 MB) | **v11** (outdated) | `ok` | 0 | Fictional 50-employee agency: 5,303 attendance, 864 KPIs, 270 payroll, 12 accounts, 14 deals, 10 contracts, 10 projects, 70 tasks, 10 payments, 146 audit rows |
| `data/e2e-*.sqlite3` (17 files) | mixed | not checked | — | Leftover browser-test databases |
| `data/backups/` (≈140 files, 75 MB) | — | — | — | Automatic pre-migration copies, mostly of e2e databases; never pruned |
| `data/uploads`, `data/business-uploads` | — | — | — | 224 KB and 80 KB of private files from test runs |

**Finding:** there are **no real business records** in the repository. Unless a production database exists elsewhere (to be confirmed), Phase Nine has no customer data to migrate. What has value is configuration knowledge: positions, KPI and report templates, workflows and services. That should be exported as seed packs.

## 5. Data-quality and design issues

1. **Single-company assumption** throughout. Reference data from one agency is injected by `platform_setup` on every start.
2. **Settings mismatch:** `settings` stores schedule values that the code ignores or forces (see technical debt TD-02).
3. **Ambiguous task completion:** `'Done'`, `'Completed'` and `'Approved'` are all treated as complete in different places (service.py:98 (legacy repo HR-PLatform `backend/service.py:98`)).
4. **Leave model:** a request must lie within one calendar year. Balances exist per year, with no accrual ledger.
5. **Payroll breakdown** is stored as a JSON text snapshot. It is good for immutability but not queryable for reporting.
6. **Invoices** have no line items or tax. Status is `Draft`/`Issued`/`Cancelled`; "Paid" is derived from payments.
7. **No archival or retention policy.** HR, AI messages, sessions and audit logs grow without limit.
8. **Sessions** are stored in the main database and never purged.

## 6. Implications for the migration strategy (input to Gate 5)

- **Source:** the SQLite file plus the `*-files/` or `data/uploads` directories, with storage keys referenced from `documents`, `business_attachments` and `document_intake`.
- **Identifier mapping:** every legacy integer ID maps to a new tenant-scoped ID (for example UUID). Keep a `legacy_id` column for reconciliation.
- **Identity split:** each `users` row becomes an identity with a tenant membership. `employees` becomes an HR profile linked to the membership. The `owner`/`admin` employees that exist only to hold an account become memberships without an HR profile.
- **Normalization targets:** JSON-in-text arrays (skills, services, required_skills, capabilities) and polymorphic references.
- **Timestamps:** convert text dates to typed `date` / `timestamptz` using the tenant timezone, with UTC for `CURRENT_TIMESTAMP` columns.
- **Validation:** row counts per table, sums of money columns per currency, FK closure, and `integrity_check` before and after migration.
- **Prerequisite:** upgrade the demo database to v15 on a copy first. It is four migrations behind.
