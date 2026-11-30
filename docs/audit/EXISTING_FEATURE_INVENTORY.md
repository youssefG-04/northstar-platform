# Existing feature inventory

Revision `cef38a0`, audited 29 Nov 2026.

**Status meanings:**

| Status | Meaning |
| --- | --- |
| **Functional** | Backend, UI, permissions and automated tests exist, and the tests passed in this audit. |
| **Partial** | The workflow exists but lacks parts an agency SaaS needs, or has a defect. |
| **Unverified** | Code exists but its key path cannot be executed here. |
| **Missing** | No implementation. |
| **Broken** | Behaviour contradicts its own interface or settings. |

Tests are the Python files in tests/ (legacy repo HR-PLatform `tests`) unless marked e2e (Playwright, tests/e2e/ (legacy repo HR-PLatform `tests/e2e`)).

## Platform and identity

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Login / logout / session | Functional | server.py (legacy repo HR-PLatform `backend/server.py`) `/api/login`; `test_services`, `logout.spec.js` | Hashed tokens, 12 h expiry, throttle 20 per 5 min per IP (in memory) |
| Password change by the user | **Missing** | No endpoint. HR sets the initial password (workflows.py:226 (legacy repo HR-PLatform `backend/workflows.py:226`)) | Users keep the password HR chose |
| Password reset / invitation / MFA / SSO | **Missing** | — | Acknowledged in SECURITY_AND_LIMITATIONS.md (legacy repo HR-PLatform `docs/SECURITY_AND_LIMITATIONS.md`) §7 |
| Roles (12 fixed) and page access | Functional, inflexible | access.py (legacy repo HR-PLatform `backend/access.py`) | One role per user; rules in code. HR can grant `owner` (see technical debt TD-04) |
| Team supervision grants | Functional | `team_access`; `/api/admin/team-access` | No revoke endpoint |
| Organization (departments, teams, positions, seniorities) | Functional | `business_catalog`, `platform_setup` | Hard-coded seed re-inserted on every start |
| Settings | **Broken** (partly) | workflows.py:188-224 (legacy repo HR-PLatform `backend/workflows.py:188-224`) | Schedule and deduction fields are shown as editable but are rejected unless they equal fixed values |
| Audit log | Functional | `audit()` in business.py:20 (legacy repo HR-PLatform `backend/business.py:20`); `/api/audit`; `test_audit` | Generic before/after JSON; scoped reading; not tamper-evident |
| Notifications | Partial | `notifications`, computed reminders in `business.reminders` | In-app only; reminders are generated when the list is fetched |
| Global search | Partial | business.py:539 (legacy repo HR-PLatform `backend/business.py:539`) | Substring scan over all scoped records in Python; capped at 50 results |
| Saved views | Partial | `/api/saved-views` | Create and list only |
| English / Arabic UI | Partial | translations.js (legacy repo HR-PLatform `frontend/translations.js`) | Dictionary keyed by English text; AI-layer screens untranslated |
| Data export | Partial | CSV per business entity, with formula-injection neutralization | No tenant-level export, no HR export |
| Data deletion | **Missing** | No HTTP `DELETE`; no erase workflow | Mistakes are handled by status changes only |
| Multi-tenancy / subscription / billing | **Missing** | No organization key in any table | — |
| Client portal | **Missing** | `users.employee_id NOT NULL UNIQUE` | Requires a different identity model |
| Public API / webhooks | **Missing** | Session-cookie API only | — |

## HR

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Employee records and history | Functional | `employees`, `employee_history`; `test_services` | Field-level hiding of salary, phone and email for non-HR |
| Employment contracts and probation alerts | Functional | `contracts`; dashboard alerts | — |
| Onboarding checklist and 3-month access window, HR exceptions | Functional | service.py:182 (legacy repo HR-PLatform `backend/service.py:182`) | — |
| Attendance check-in/out, geofence | Partial | service.py:494-532 (legacy repo HR-PLatform `backend/service.py:494-532`) | Fixed 09:00 / 11:00 / 18:00 thresholds hard-coded; location comes from the browser (can be spoofed) |
| Absence review, corrections, CSV timesheet import | Functional | `review_attendance`, `correct_attendance`, `import_attendance`; `test_audit` | Corrections keep before/after copies |
| Leave types, balances, multi-step approval chains | Functional | `prepare_leave`, `decide_leave`; `test_services` | No accrual, no carryover, no cancellation after approval, cannot span years |
| Holidays | Functional | `holidays` | Single calendar per company |
| Payroll simulate / prepare / approve, immutable snapshot | Functional (calculation only) | service.py:588-654 (legacy repo HR-PLatform `backend/service.py:588-654`) | No tax, social insurance, bank files or payslip distribution beyond PDF. Unauthorized absence = 4 days' salary, fixed |
| Salary components | Functional | `salary_components` | Blocked once the period is finalized |
| Recruitment: jobs, candidates, interviews, CV text, hire | Functional | `hire_candidate`; `test_extended` | Skill matching by keyword |
| KPIs, templates per position/seniority, significant-change justification | Functional | `people_policy.before_update` | — |
| Evaluations: submit → independent approval → publish → appeal → reevaluation | Functional | evaluations.py (legacy repo HR-PLatform `backend/evaluations.py`); `test_intelligence` | Added 24 Nov |
| Monthly role-specific reports, reviewer feedback, revision | Functional | `report_templates`, `/reports/{id}/revise` | — |
| Training: courses, plans, attendance, pre/post scores | Functional | `insights.training` | — |
| Skills, career paths, readiness | Functional | `employee_skills`, `career_paths`, `career_readiness` | — |
| Development plans with approval (planner) | Functional | planner.py (legacy repo HR-PLatform `backend/planner.py`) | — |
| Surveys with anonymity threshold, monthly uniqueness | Functional | `workflows.survey` | Fixed theme keywords |
| Confidential complaints with anonymous token follow-up | Functional | `workflows.cases`; `/api/feedback` | Strong privacy design |
| Recognition, announcements, knowledge articles | Functional | catalog entities | — |
| Resignation and offboarding checklist | Functional | `resignation_action` | — |
| Termination proposal → HR/legal review → owner approval → completion | Functional | `people_policy.termination` | — |

## CRM and sales

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Companies, contacts, duplicate checks | Functional | `validate_values` | Name equality only for company duplicates |
| Leads with configurable statuses, sources, scoring field | Functional | `leads`, `lead_statuses` | Score is entered manually |
| Lead → company + contact + deal conversion | Functional | business.py:308 (legacy repo HR-PLatform `backend/business.py:308`) | Currency hard-coded to EGP |
| Deals, pipeline stages, kanban, close confirmation, loss reason | Functional | `pipeline` view; `test_platform` | — |
| Activities (calls, meetings, emails as records) | Partial | `activities` | No email or calendar sync |
| Quotations: lines, versions, discount, internal approval, client status | Functional | `quotation_action` | No tax lines, no e-signature, no client-facing link |
| Client contracts with approval and frozen terms | Functional | `validate_values` | — |
| Sales targets, achievement, forecast snapshots | Functional | `analytics`, `/api/forecasts` | Forecast = probability-weighted pipeline |
| Custom fields (EAV), CSV import/export | Functional | `crm_custom_fields`, `import_records` | All-or-nothing import, up to 500 rows |
| Service catalog | Partial | `services` | Any sales employee may edit prices (TD-05) |

## Delivery (projects)

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Projects from approved contracts, templates → milestones | Functional | `create('projects')` | One contract → many projects; revenue not allocated across them |
| Members with capabilities, departments | Functional | `project_members` | — |
| Tasks, team-first assignment, dependencies with cycle check | Functional | `validate_task`, `/tasks/{id}/dependencies` | `tasks.employee_id NOT NULL`: no unassigned backlog |
| Deliverables with department workflow fields, review, versions | Functional | `review_deliverable` | Asset is a URL or attachment; no proofing or annotation |
| Risks, milestones, campaigns (ad spend kept separate from fees) | Functional | `campaigns` | Metrics are entered by hand; no ad-platform sync |
| Time records → task actual hours | Partial | `time_records`, `refresh_time` | No approval, no billable flag, no rates, no timer |
| Project costs, profitability | Partial | `analytics` | Profit shown only when one project per contract and cost data exist; effort cost is derived from salary |
| Resource scheduling / capacity calendar | Partial | planner.py (legacy repo HR-PLatform `backend/planner.py`) | Weekly capacity and allocation suggestions; no calendar or bookings |
| Client feedback | Functional | `client_feedback` | Recorded internally; no client survey |

## Finance

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Invoices (contract-backed), receipts allocated per invoice | Partial | `invoices`, `payments` | Single amount: no line items, tax, credit notes, numbering policy or PDF send-out |
| Collections status (paid, overdue) | Functional | computed in `records('invoices')` | — |
| Vendor bills, expense claims (with approval separation) | Partial | documents.py (legacy repo HR-PLatform `backend/documents.py`) | No payment, no ledger |
| Bank transaction import (CSV, deduplicated) | Partial | `bank_transactions` | No reconciliation |
| Ledger, chart of accounts, tax, multi-currency FX | **Missing** | — | Per-currency totals without conversion |
| Budgets per project (money/hours burn) | Partial | `projects.budget_cents`, `estimated_hours` | Displayed; no burn alerts |

## Reporting and analytics

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Role dashboards (10 views) with date range and drill-down | Functional | dashboards.py (legacy repo HR-PLatform `backend/dashboards.py`) | Expensive queries (see TD-03) |
| Commercial analytics (pipeline, win rate, cycle, clients, services) | Functional | `business.analytics` | — |
| Workforce, attendance, performance insights | Functional | insights.py (legacy repo HR-PLatform `backend/insights.py`) | — |
| Server PDF reports (payslip, quotation, project, summaries; Arabic) | Functional | `report_pdf`, `system_reports`; `test_report_pipeline` | — |
| Client-facing reports | **Missing** | — | — |

## AI and automation

| Feature | Status | Evidence | Notes |
| --- | --- | --- | --- |
| Ask AI with scoped read tools, proposals for writes | **Unverified** live; Functional against a mocked provider | ai.py (legacy repo HR-PLatform `backend/ai.py`), ai_tools.py (legacy repo HR-PLatform `backend/ai_tools.py`); `test_intelligence`, `test_ai_providers` | OpenAI Responses-compatible or Gemini; no credentials available here |
| Automations (deadline risk, evaluation readiness, CRM follow-up, overdue invoices) | Functional | automation.py (legacy repo HR-PLatform `backend/automation.py`) | In-process daemon thread; does not survive multiple processes |
| Document intake: classification, extraction, review, apply | Functional (rules); OCR Unverified | documents.py (legacy repo HR-PLatform `backend/documents.py`) | Rule-based; OCR needs Tesseract |
| Planner: skill gaps, workload, allocation, capacity forecast | Functional | planner.py (legacy repo HR-PLatform `backend/planner.py`) | Heuristic weights, not calibrated |
