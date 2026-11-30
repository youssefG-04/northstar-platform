# Reconciliation report — northstar-demo-company.sqlite3

Organization `019b76da-a800-72bb-8dfd-9bb986001d1a` · source schema v11 · 1964 entity records · 6415 archived rows · 0 rejects · 53 review items

**25 checks passed, 0 failed.**

| Check | Result | Detail |
|---|---|---|
| source copy unchanged during transform (sha256) | PASS |  |
| every source table has a disposition and every row is accounted for (migrated + rejected | archived | excluded) | PASS |  |
| all IDs are valid UUIDv7 | PASS |  |
| all IDs unique across entities | PASS | 0 duplicates e.g. [] |
| every record belongs to the one migrated organization | PASS |  |
| required fields present | PASS |  |
| enumerated values valid | PASS |  |
| referential integrity: no dangling references | PASS | 0 e.g. [] |
| reconcile: employee profiles (excluding legacy admin placeholder rows) | PASS | 49 vs 49 |
| reconcile: login identities | PASS | 50 vs 50 |
| reconcile: monthly compensation total (minor units) | PASS | 147200000 vs 147200000 |
| reconcile: agreement value by currency | PASS | {'EGP': 123000000} vs {'EGP': 123000000} |
| reconcile: billing schedules sum to agreement value | PASS | {'019b76da-a800-723e-9a09-2c1f38da1707': 12600000, '019b76da-a800-707c-ba89-fe955cf6d6eb': 15800000, '019b76da-a800-7c79-8699-f51e0b418a43': 9400000, '019b76da- |
| reconcile: payments by currency | PASS | {'EGP': 61500000} vs {'EGP': 61500000} |
| reconcile: invoices by currency | PASS | {} vs {} |
| reconcile: proposal totals recomputed from lines = legacy totals (count of mismatches) | PASS | 0 vs 0 |
| reconcile: time logged (minutes) | PASS | 1800 vs 1800 |
| reconcile: project budgets total | PASS | 108300000 vs 108300000 |
| reconcile: client media spend total (kept out of revenue) | PASS | 21660000 vs 21660000 |
| reconcile: task status distribution (mapped) | PASS | {'blocked': 3, 'done': 10, 'in_progress': 30, 'todo': 27} vs {'blocked': 3, 'done': 10, 'in_progress': 30, 'todo': 27} |
| reconcile: leave balances per person-year (count of mismatches) | PASS | 0 vs 0 |
| compensation only in compensation_records (COMP class) | PASS | Counter() |
| no password hashes or session tokens in output | PASS |  |
| restricted archives tagged (payroll, complaints, candidates) | PASS |  |
| deterministic: re-run produces byte-identical output files | PASS | 77 files compared |

## Table accounting

| Legacy table | Disposition | Source rows | Migrated/archived | Rejected | Excluded |
|---|---|---|---|---|---|
| accounts | migrate | 12 | 12 | 0 | 0 |
| activities | migrate | 10 | 10 | 0 | 0 |
| ai_interactions | exclude | 0 | 0 | 0 | 0 |
| ai_messages | exclude | 0 | 0 | 0 | 0 |
| announcements | archive | 3 | 3 | 0 | 0 |
| approval_history | archive | 9 | 9 | 0 | 0 |
| articles | archive | 4 | 4 | 0 | 0 |
| attendance | archive | 5303 | 5303 | 0 | 0 |
| attendance_reviews | archive | 139 | 139 | 0 | 0 |
| audit_logs | archive | 146 | 146 | 0 | 0 |
| business_attachments | migrate | 0 | 0 | 0 | 0 |
| campaigns | migrate | 10 | 10 | 0 | 0 |
| candidates | archive | 3 | 3 | 0 | 0 |
| case_access | archive | 0 | 0 | 0 | 0 |
| case_history | archive | 0 | 0 | 0 | 0 |
| checklists | archive | 240 | 240 | 0 | 0 |
| client_contracts | migrate | 10 | 10 | 0 | 0 |
| client_feedback | archive | 6 | 6 | 0 | 0 |
| complaint_bookmarks | exclude | 0 | 0 | 0 | 0 |
| complaints | archive | 0 | 0 | 0 | 0 |
| contacts | migrate | 12 | 12 | 0 | 0 |
| contracts | migrate | 48 | 48 | 0 | 0 |
| courses | archive | 4 | 4 | 0 | 0 |
| crm_custom_fields | migrate | 0 | 0 | 0 | 0 |
| custom_values | migrate | 0 | 0 | 0 | 0 |
| deals | migrate | 14 | 14 | 0 | 0 |
| deliverable_reviews | migrate | 6 | 6 | 0 | 0 |
| deliverables | migrate | 10 | 10 | 0 | 0 |
| delivery_workflows | migrate | 11 | 11 | 0 | 0 |
| demo_company_meta | exclude | 2 | 0 | 0 | 2 |
| departments | migrate | 14 | 14 | 0 | 0 |
| documents | migrate | 0 | 0 | 0 | 0 |
| employee_history | archive | 0 | 0 | 0 | 0 |
| employee_skills | migrate | 0 | 0 | 0 | 0 |
| employees | migrate | 50 | 50 | 0 | 0 |
| forecast_snapshots | archive | 0 | 0 | 0 | 0 |
| interviews | archive | 1 | 1 | 0 | 0 |
| jobs | archive | 1 | 1 | 0 | 0 |
| kpi_templates | migrate | 56 | 56 | 0 | 0 |
| kpis | migrate | 864 | 864 | 0 | 0 |
| lead_sources | migrate | 5 | 5 | 0 | 0 |
| lead_statuses | migrate | 8 | 8 | 0 | 0 |
| leads | migrate | 12 | 12 | 0 | 0 |
| learning_plans | archive | 48 | 48 | 0 | 0 |
| leave_approval_steps | archive | 10 | 10 | 0 | 0 |
| leave_balances | migrate | 48 | 48 | 0 | 0 |
| leave_requests | migrate | 10 | 10 | 0 | 0 |
| leave_types | migrate | 6 | 6 | 0 | 0 |
| milestones | migrate | 30 | 30 | 0 | 0 |
| monthly_survey_receipts | archive | 6 | 6 | 0 | 0 |
| notification_keys | exclude | 1 | 0 | 0 | 1 |
| notifications | exclude | 49 | 0 | 0 | 49 |
| onboarding_exceptions | archive | 1 | 1 | 0 | 0 |
| payments | migrate | 10 | 10 | 0 | 0 |
| payroll | archive | 270 | 270 | 0 | 0 |
| performance_notes | archive | 0 | 0 | 0 | 0 |
| performance_periods | migrate | 6 | 6 | 0 | 0 |
| permissions | exclude | 9 | 0 | 0 | 9 |
| pipeline_stages | migrate | 6 | 6 | 0 | 0 |
| positions | migrate | 20 | 20 | 0 | 0 |
| project_costs | migrate | 4 | 4 | 0 | 0 |
| project_departments | exclude | 80 | 0 | 0 | 80 |
| project_members | migrate | 88 | 88 | 0 | 0 |
| project_risks | migrate | 7 | 7 | 0 | 0 |
| project_templates | migrate | 7 | 7 | 0 | 0 |
| projects | migrate | 10 | 10 | 0 | 0 |
| quotation_lines | migrate | 10 | 10 | 0 | 0 |
| quotations | migrate | 10 | 10 | 0 | 0 |
| recognition | archive | 2 | 2 | 0 | 0 |
| report_templates | archive | 14 | 14 | 0 | 0 |
| reports | archive | 144 | 144 | 0 | 0 |
| resignations | archive | 0 | 0 | 0 | 0 |
| review_discussions | archive | 0 | 0 | 0 | 0 |
| role_permissions | exclude | 11 | 0 | 0 | 11 |
| roles | exclude | 12 | 0 | 0 | 12 |
| salary_components | archive | 0 | 0 | 0 | 0 |
| sales_targets | migrate | 2 | 2 | 0 | 0 |
| saved_views | exclude | 0 | 0 | 0 | 0 |
| schema_versions | exclude | 11 | 0 | 0 | 11 |
| seniorities | migrate | 5 | 5 | 0 | 0 |
| services | migrate | 7 | 7 | 0 | 0 |
| sessions | exclude | 1 | 0 | 0 | 1 |
| settings | migrate | 18 | 18 | 0 | 0 |
| survey_receipts | archive | 6 | 6 | 0 | 0 |
| survey_responses | archive | 6 | 6 | 0 | 0 |
| surveys | archive | 1 | 1 | 0 | 0 |
| task_comments | migrate | 0 | 0 | 0 | 0 |
| task_dependencies | migrate | 0 | 0 | 0 | 0 |
| tasks | migrate | 70 | 70 | 0 | 0 |
| team_access | migrate | 0 | 0 | 0 | 0 |
| teams | migrate | 16 | 16 | 0 | 0 |
| termination_requests | archive | 0 | 0 | 0 | 0 |
| time_records | migrate | 10 | 10 | 0 | 0 |
| training_attendance | archive | 48 | 48 | 0 | 0 |
| users | migrate | 50 | 50 | 0 | 0 |
