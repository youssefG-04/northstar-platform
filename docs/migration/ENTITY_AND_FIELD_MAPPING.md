# Entity and field mapping (legacy Northstar → new platform)

**Source of truth:** [tools/common.py](tools/common.py), which holds `DISPOSITION` for every table, `ROLE_MAP` and `TASK_STATUS`, and [tools/transform.py](tools/transform.py), which holds the field mappings. This document summarizes them for review.

**Target names** follow [../architecture/DATABASE_ARCHITECTURE.md](../architecture/DATABASE_ARCHITECTURE.md) (`schema.table`).

## 1. Global transformation rules

| Topic | Rule |
| --- | --- |
| Identifiers | New ID = deterministic **UUIDv7**: the timestamp comes from the record date (`created_at`, `joined`, `issued`…) or 2026-01-01, and the remaining bits from SHA-256 of `(tenant slug, legacy table, legacy id)`. Every mapping is written to `external_ids` |
| Tenant | All records get the new `organization_id`. References are always within that organization (validated) |
| Money | Legacy `*_cents` → `*_minor`, unchanged. Currency comes from the agreement (finance and delivery records) or from `settings.currency` |
| Business dates | ISO `date`. Invalid values → reject |
| Timestamps | Legacy `CURRENT_TIMESTAMP` values are UTC → `timestamptz`. Naive local times (check-in style) are interpreted in `settings.timezone` and converted to UTC |
| Creation dates | Companies, contacts, leads, opportunities, activities, proposals and agreements keep their legacy `created_at` (UTC); a proposal's issue date is its creation date (added for S1.12 part 5b, with opportunity notes). Projects and deliverables keep theirs too (S1.12 part 5c) |
| Durations | Legacy hours (REAL) → integer minutes, `round(hours × 60)` |
| JSON-in-text lists | Parsed into arrays. Duplicate or blank values are removed, with a review item. Invalid JSON → review |
| Bilingual names | Legacy names → `*_en`. `*_ar` left empty and requested in review (legacy stored one language) |
| Enumerations | Mapped explicitly (below). Unknown values → reject, never guessed |
| Sensitive classes | Salary → `people.compensation_records` (`COMP`). Phone and work email → `people.personal_details` (`PERS`). Sick leave → `HLTH`-tagged requests. KPIs and evaluations → `PERF` |
| Secrets | Password hashes, sessions and complaint bookmark tokens are **never** migrated |

## 2. Identity and roles

| Legacy | New | Notes |
| --- | --- | --- |
| `users` (email, password_hash, role) | `iam.identities` (email lowercased, `status=invitation_required`, `password_migrated=false`) + `iam.memberships` (`type=staff`, `status=invited`, or `deactivated` for ended employees) | Every user must set a new password (legacy hashes not migrated; all demo accounts used the public password) |
| `users.role` | `iam.membership_roles` (template + scope + sensitive classes) | Mapping below |
| `team_access` | Extra `membership_roles` with `scope=team` | — |
| `roles`, `permissions`, `role_permissions` | Excluded | Replaced by role templates |
| Legacy `admin` employee row | Membership **without** employee profile or compensation | The legacy schema forced a placeholder employee per login |

| Legacy role | Role template | Scope | Classes | Review |
| --- | --- | --- | --- | --- |
| owner | organization_owner | organization | COMP, COST | — |
| hr | hr_manager | organization | COMP, PERS, HLTH, PERF | — |
| manager | department_head | department | — | — |
| leader | team_lead | team | — | — |
| employee | team_member | own | — | — |
| sales | sales_representative | own | — | — |
| sales_leader | sales_manager | team | — | ✓ (legacy managed a single team) |
| sales_manager | sales_manager | team | — | — |
| accountant | finance_staff | organization | COST | ✓ (confirm whether Finance Manager is intended) |
| project_manager | project_manager | own (plus project assignments) | — | — |
| executive | executive | organization | COST | — |
| admin | agency_admin | organization | — | — |

## 3. Entity mapping (migrated tables)

| Legacy table | New entity / entities | Key field rules |
| --- | --- | --- |
| `settings` | `iam.organizations`, `iam.legal_entities`, `tenancy.policies` (work week, leave, approvals) | Country inferred from the timezone (review). Tax registration and e-invoicing profile → **needs input** |
| `departments`, `teams`, `positions`, `seniorities`, `career_paths` | `people.*` | `teams.leader_id` / `manager_id` → profile IDs. `positions.required_skills` → `people.position_skills` |
| `employees` | `people.employee_profiles` + `people.compensation_records` + `people.personal_details` + declared `people.skill_assessments` (level null) | Status: Active/Onboarding/Notice/Archived → active/onboarding/notice/ended. Weekly capacity from settings (hours/day × workdays). Salary history before migration stays in the archived `employee_history` |
| `contracts` (employment) | `people.employment_terms` | start, end, probation, notice |
| `employee_skills` | `people.skill_assessments` | proficiency → level |
| `leave_types` | `people.leave_types` | `payroll_factor` → `unpaid_fraction` |
| `leave_requests` | `people.leave_requests` + `people.leave_request_days` | Days are expanded by the legacy count mode (calendar or workdays minus holidays). Status Pending/Approved/Rejected |
| `leave_balances` | `people.leave_ledger_entries`: `entitlement` (+), `usage` (−, one per approved deducting request), `legacy_adjustment` (− for any legacy "used" not explained by requests) + review | Reconciliation: Σ ledger = entitlement − used for every person-year |
| `holidays` | `people.holidays` (linked to the legal entity) | — |
| `performance_periods`, `kpi_templates`, `kpis`, `evaluations`, `evaluation_appeals` | `people.evaluation_cycles`, `kpi_templates`, `kpis`, `evaluations`, `evaluation_appeals` (**loaded in R3**) | `PERF` class |
| `accounts` | `crm.companies` | Status: Prospect → prospect, Active client → client, Former client → former (unknown → prospect + review). `business_info` + `notes` → notes |
| `contacts`, `lead_sources`, `lead_statuses`, `leads`, `activities`, `sales_targets`, `crm_custom_fields`, `custom_values` | `crm.*` | Owners → **membership** IDs. `leads.converted_deal_id` → `converted_opportunity_id` |
| `pipeline_stages`, `deals` | `crm.stages`, `crm.opportunities` | Stage outcome lowercased. `converted_contract_id` → `converted_agreement_id` |
| `services` | `commercial.services` (+ a "Legacy price list" rate card for priced services) | Unit, Arabic name and effort templates → **needs input** |
| `quotations`, `quotation_lines` | `commercial.proposals`, `commercial.proposal_lines` | Status: Draft/Pending approval/Approved/Rejected/Returned for revision → draft/submitted/approved/rejected/returned. Discount % → basis points. Lines tax code `LEGACY_UNSPECIFIED`. **Totals recomputed = legacy totals** (validated) |
| `client_contracts` | `commercial.agreements` (+ `billing_schedule_items` parsed from payment terms) | Status: Draft → draft; Approved → active (end ≥ migration date) or ended. Type inferred (retainer if the terms say monthly; otherwise fixed) → **review**. "50% on approval; 50% on delivery milestones" → two items whose sum equals the value (validated). In Northstar (S1.12 part 5d): billing items on the agreement's current version, due at its start for an "approval"-like trigger and at its end otherwise, settled in sequence only by imported issued invoices |
| `project_templates`, `delivery_workflows` | `delivery.project_templates`, `delivery.deliverable_types` | — |
| `projects`, `project_members`, `milestones`, `project_risks` | `delivery.projects`, `project_members`, `milestones`, `risks` | Hours → minutes. Currency from the agreement |
| `campaigns` | `results.campaigns` | Advertising budget and spend → **media** budget and spend (never revenue). Legacy manual metrics kept as `legacy_metrics` |
| `tasks`, `task_dependencies`, `task_comments` | `delivery.tasks`, `task_dependencies`, `collab.comments` (internal) | Status: To do → todo; In progress → in_progress; Under Review → in_review; Revision Required → changes_requested; Blocked → blocked; Done, Completed, Approved → done (`approved=true` for Approved). Legacy `actual_hours` kept as `legacy_actual_minutes` |
| `deliverables`, `deliverable_reviews` | `delivery.deliverables`, `deliverable_reviews` | Status mapped; `content_data` parsed |
| `time_records` | `resourcing.time_entries` + `resourcing.timesheets` (one per person-week from the legacy work-week start) | Timesheets `approved` with a note (legacy had no approval). `billable` inferred (project with an agreement) → review |
| `invoices` | `finance.invoices` (series `LEGACY`, `einvoice_status=not_applicable_legacy`) + one `invoice_line` | Status: Draft/Issued/Cancelled → draft/issued/void. No tax breakdown → **Finance review**. In Northstar (S1.12 part 5d): issued ones keep the legacy number, frozen with rate 1 (or the rate on the issue date) and their parties, issued by nobody, never e-invoiced; void and draft ones have no number, the legacy number on the line's reason |
| `payments` | `finance.payments` (+ `payment_allocations` when legacy `invoice_id` exists) | Unallocated receipts → client credit + review. In Northstar: method "other", the agreement's number in the note; an empty reference → LEGACY-<legacy id>, a repeated one for the same client → "(2)"; allocations only to an issued invoice in the same currency |
| `project_costs` | `finance.project_costs` | Kind: Internal / External production / Advertising spend → internal / external_production / media_spend. Kept aside in Northstar until vendor bills (R2) |
| `vendor_bills`, `expense_claims` | `finance.vendor_bills`, `finance.expenses` | v15 only |
| `documents`, `business_attachments` | `files.files` (SHA-256, size, `scan_status=pending`) | Missing object → reject |

## 4. Archived tables (read-only history; tagged)

| Tables | Classification |
| --- | --- |
| `payroll`, `salary_components`, `attendance`, `attendance_reviews`, `attendance_corrections`, `complaints`, `case_history`, `case_access`, `jobs`, `candidates`, `interviews`, `employee_history`, `resignations`, `termination_requests`, `performance_notes`, `review_discussions`, `audit_logs` | **restricted** (encrypted; Owner and HR access; legal retention) |
| `leave_approval_steps`, `approval_history`, `reports`, `report_templates`, `courses`, `learning_plans`, `training_attendance`, `development_plans`, `checklists`, `onboarding_exceptions`, `surveys`, `survey_responses`, `survey_receipts`, `monthly_survey_receipts`, `recognition`, `articles`, `announcements`, `client_feedback`, `forecast_snapshots`, `document_categories`, `document_intake`, `bank_transactions` | internal |

## 5. Excluded tables

| Table(s) | Reason |
| --- | --- |
| `sessions`, `complaint_bookmarks` | Security: tokens are never migrated |
| `roles`, `permissions`, `role_permissions` | Replaced by role templates |
| `notifications`, `notification_keys`, `automation_runs`, `recommendations` | Transient |
| `ai_interactions`, `ai_messages`, `ai_tool_calls`, `ai_actions`, `ai_usage` | Privacy minimization; metering restarts |
| `automations` | Built-ins are re-created by the platform |
| `saved_views` | UI-specific |
| `project_departments` | Derived from project members in the new model |
| `schema_versions`, `demo_company_meta` | Technical |
