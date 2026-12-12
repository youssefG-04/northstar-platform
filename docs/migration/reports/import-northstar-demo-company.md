# Legacy import — Your Company

Organization `019b76da-a800-72bb-8dfd-9bb986001d1a`

**17 reconciliation items passed, 0 failed.** 7513 records kept aside; 86 review items.

## Reconciliation

| Item | Legacy | Northstar | Result |
|---|---|---|---|
| employee profiles (excluding legacy admin placeholder rows) | `49` | `49` | PASS |
| login identities | `50` | `50` | PASS |
| monthly compensation total (minor units) | `147200000` | `147200000` | PASS |
| leave balance for every person and year (units) | 48 values | 48 values | PASS |
| records kept aside, by entity | 36 values | 36 values | PASS |
| legacy ids recorded | `1897` | `1897` | PASS |
| CRM and commercial records loaded or kept aside, by entity | 11 values | 11 values | PASS |
| agreement value by currency | `{"EGP": 123000000}` | `{"EGP": 123000000}` | PASS |
| proposal totals = legacy totals (count of mismatches) | `0` | `0` | PASS |
| delivery and time records loaded or kept aside, by entity | 12 values | 12 values | PASS |
| time logged (minutes) | `1800` | `1800` | PASS |
| project budgets total | `108300000` | `108300000` | PASS |
| client media spend total (kept out of revenue) | `21660000` | `21660000` | PASS |
| invoices, payments, billing schedules and costs loaded or kept aside, by entity | 6 values | 6 values | PASS |
| payments by currency | `{"EGP": 61500000}` | `{"EGP": 61500000}` | PASS |
| invoices by currency | `{}` | `{}` | PASS |
| billing schedules sum to agreement value | 10 values | 10 values | PASS |

## Loaded

| Records | Count |
|---|---|
| legal entities | 1 |
| memberships | 50 |
| identities created | 50 |
| identities reused | 0 |
| class grants | 0 |
| units | 30 |
| placements | 49 |
| leaders | 20 |
| skills | 21 |
| positions | 20 |
| seniorities | 5 |
| profiles | 49 |
| pay | 49 |
| assessed skills | 0 |
| leave types | 4 |
| leave requests | 9 |
| leave ledger | 55 |
| holidays | 0 |
| lead sources | 5 |
| pipeline stages | 6 |
| companies | 12 |
| contacts | 12 |
| leads | 12 |
| opportunities | 14 |
| activities | 10 |
| sales targets | 2 |
| services | 7 |
| proposals | 10 |
| agreements | 10 |
| project templates | 7 |
| deliverable types | 11 |
| projects | 10 |
| project members | 88 |
| milestones | 30 |
| risks | 7 |
| tasks | 70 |
| task dependencies | 0 |
| deliverables | 10 |
| campaigns | 10 |
| timesheets | 7 |
| time entries | 10 |
| invoices | 0 |
| invoice lines | 0 |
| payments | 10 |
| payment allocations | 0 |
| billing schedule items | 20 |

## Kept aside

| Entity | Records |
|---|---|
| archive:announcements | 3 |
| archive:approval_history | 9 |
| archive:articles | 4 |
| archive:attendance | 5303 |
| archive:attendance_reviews | 139 |
| archive:audit_logs | 146 |
| archive:candidates | 3 |
| archive:checklists | 240 |
| archive:client_feedback | 6 |
| archive:courses | 4 |
| archive:interviews | 1 |
| archive:jobs | 1 |
| archive:learning_plans | 48 |
| archive:leave_approval_steps | 10 |
| archive:monthly_survey_receipts | 6 |
| archive:onboarding_exceptions | 1 |
| archive:payroll | 270 |
| archive:recognition | 2 |
| archive:report_templates | 14 |
| archive:reports | 144 |
| archive:survey_receipts | 6 |
| archive:survey_responses | 6 |
| archive:surveys | 1 |
| archive:training_attendance | 48 |
| delivery.deliverable_reviews | 6 |
| delivery.project_budgets | 10 |
| finance.project_costs | 4 |
| people.employment_terms | 48 |
| people.evaluation_cycles | 6 |
| people.kpi_templates | 56 |
| people.kpis | 864 |
| people.leave_requests | 1 |
| people.leave_types | 2 |
| people.skill_assessments | 90 |
| results.campaign_results | 10 |
| tenancy.policies | 1 |

## Review queue

| Entity | Kind | Items |
|---|---|---|
| billing | confirm | 2 |
| commercial.agreements | confirm | 20 |
| commercial.billing_schedule_items | confirm | 10 |
| commercial.proposals | confirm | 1 |
| commercial.services | configure | 1 |
| commercial.services | needs_input | 7 |
| crm | confirm | 1 |
| delivery | confirm | 2 |
| delivery.deliverable_reviews | confirm | 1 |
| delivery.project_templates | confirm | 1 |
| delivery.projects | confirm | 1 |
| finance.payments | confirm | 10 |
| finance.project_costs | confirm | 1 |
| iam.legal_entities | confirm | 1 |
| iam.legal_entities | needs_input | 1 |
| iam.membership_roles | confirm_role | 3 |
| iam.memberships | info | 1 |
| iam.organizations | confirm | 1 |
| people.departments | confirm | 1 |
| people.employee_profiles | confirm | 1 |
| people.employee_profiles | data_quality | 8 |
| people.leave_ledger_entries | reconcile | 1 |
| people.leave_requests | ask_again | 1 |
| people.leave_types | configure | 3 |
| people.personal_details | confirm | 1 |
| people.skill_assessments | assess | 1 |
| resourcing.time_entries | confirm | 1 |
| resourcing.timesheets | confirm | 1 |
| results.campaigns | confirm | 1 |
| tenancy.policies | configure | 1 |
