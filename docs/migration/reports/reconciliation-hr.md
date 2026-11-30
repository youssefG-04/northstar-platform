# Reconciliation report — hr.sqlite3

Organization `019b76da-a800-7330-8c51-aaca46387f71` · source schema v15 · 411 entity records · 344 archived rows · 0 rejects · 9 review items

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
| reconcile: employee profiles (excluding legacy admin placeholder rows) | PASS | 12 vs 12 |
| reconcile: login identities | PASS | 12 vs 12 |
| reconcile: monthly compensation total (minor units) | PASS | 41900000 vs 41900000 |
| reconcile: agreement value by currency | PASS | {} vs {} |
| reconcile: billing schedules sum to agreement value | PASS | {} vs {} |
| reconcile: payments by currency | PASS | {} vs {} |
| reconcile: invoices by currency | PASS | {} vs {} |
| reconcile: proposal totals recomputed from lines = legacy totals (count of mismatches) | PASS | 0 vs 0 |
| reconcile: time logged (minutes) | PASS | 0 vs 0 |
| reconcile: project budgets total | PASS | 0 vs 0 |
| reconcile: client media spend total (kept out of revenue) | PASS | 0 vs 0 |
| reconcile: task status distribution (mapped) | PASS | {'done': 12, 'in_progress': 12, 'todo': 12} vs {'done': 12, 'in_progress': 12, 'todo': 12} |
| reconcile: leave balances per person-year (count of mismatches) | PASS | 0 vs 0 |
| compensation only in compensation_records (COMP class) | PASS | Counter() |
| no password hashes or session tokens in output | PASS |  |
| restricted archives tagged (payroll, complaints, candidates) | PASS |  |
| deterministic: re-run produces byte-identical output files | PASS | 51 files compared |

## Table accounting

| Legacy table | Disposition | Source rows | Migrated/archived | Rejected | Excluded |
|---|---|---|---|---|---|
| accounts | migrate | 0 | 0 | 0 | 0 |
| activities | migrate | 0 | 0 | 0 | 0 |
| ai_actions | exclude | 0 | 0 | 0 | 0 |
| ai_interactions | exclude | 1 | 0 | 0 | 1 |
| ai_messages | exclude | 2 | 0 | 0 | 2 |
| ai_tool_calls | exclude | 0 | 0 | 0 | 0 |
| ai_usage | exclude | 0 | 0 | 0 | 0 |
| announcements | archive | 3 | 3 | 0 | 0 |
| approval_history | archive | 0 | 0 | 0 | 0 |
| articles | archive | 4 | 4 | 0 | 0 |
| attendance | archive | 182 | 182 | 0 | 0 |
| attendance_corrections | archive | 0 | 0 | 0 | 0 |
| attendance_reviews | archive | 0 | 0 | 0 | 0 |
| audit_logs | archive | 5 | 5 | 0 | 0 |
| automation_runs | exclude | 9 | 0 | 0 | 9 |
| automations | exclude | 4 | 0 | 0 | 4 |
| bank_transactions | archive | 0 | 0 | 0 | 0 |
| business_attachments | migrate | 0 | 0 | 0 | 0 |
| campaigns | migrate | 0 | 0 | 0 | 0 |
| candidates | archive | 3 | 3 | 0 | 0 |
| career_paths | migrate | 0 | 0 | 0 | 0 |
| case_access | archive | 0 | 0 | 0 | 0 |
| case_history | archive | 0 | 0 | 0 | 0 |
| checklists | archive | 60 | 60 | 0 | 0 |
| client_contracts | migrate | 0 | 0 | 0 | 0 |
| client_feedback | archive | 0 | 0 | 0 | 0 |
| complaint_bookmarks | exclude | 0 | 0 | 0 | 0 |
| complaints | archive | 0 | 0 | 0 | 0 |
| contacts | migrate | 0 | 0 | 0 | 0 |
| contracts | migrate | 12 | 12 | 0 | 0 |
| courses | archive | 4 | 4 | 0 | 0 |
| crm_custom_fields | migrate | 0 | 0 | 0 | 0 |
| custom_values | migrate | 0 | 0 | 0 | 0 |
| deals | migrate | 0 | 0 | 0 | 0 |
| deliverable_reviews | migrate | 0 | 0 | 0 | 0 |
| deliverables | migrate | 0 | 0 | 0 | 0 |
| delivery_workflows | migrate | 11 | 11 | 0 | 0 |
| departments | migrate | 14 | 14 | 0 | 0 |
| development_plans | archive | 0 | 0 | 0 | 0 |
| document_categories | archive | 10 | 10 | 0 | 0 |
| document_intake | archive | 0 | 0 | 0 | 0 |
| documents | migrate | 0 | 0 | 0 | 0 |
| employee_history | archive | 0 | 0 | 0 | 0 |
| employee_skills | migrate | 0 | 0 | 0 | 0 |
| employees | migrate | 12 | 12 | 0 | 0 |
| evaluation_appeals | migrate | 0 | 0 | 0 | 0 |
| evaluations | migrate | 0 | 0 | 0 | 0 |
| expense_claims | migrate | 0 | 0 | 0 | 0 |
| forecast_snapshots | archive | 0 | 0 | 0 | 0 |
| holidays | migrate | 0 | 0 | 0 | 0 |
| interviews | archive | 1 | 1 | 0 | 0 |
| invoices | migrate | 0 | 0 | 0 | 0 |
| jobs | archive | 1 | 1 | 0 | 0 |
| kpi_templates | migrate | 56 | 56 | 0 | 0 |
| kpis | migrate | 72 | 72 | 0 | 0 |
| lead_sources | migrate | 5 | 5 | 0 | 0 |
| lead_statuses | migrate | 8 | 8 | 0 | 0 |
| leads | migrate | 0 | 0 | 0 | 0 |
| learning_plans | archive | 12 | 12 | 0 | 0 |
| leave_approval_steps | archive | 0 | 0 | 0 | 0 |
| leave_balances | migrate | 12 | 12 | 0 | 0 |
| leave_requests | migrate | 2 | 2 | 0 | 0 |
| leave_types | migrate | 6 | 6 | 0 | 0 |
| milestones | migrate | 0 | 0 | 0 | 0 |
| monthly_survey_receipts | archive | 6 | 6 | 0 | 0 |
| notification_keys | exclude | 17 | 0 | 0 | 17 |
| notifications | exclude | 29 | 0 | 0 | 29 |
| onboarding_exceptions | archive | 0 | 0 | 0 | 0 |
| payments | migrate | 0 | 0 | 0 | 0 |
| payroll | archive | 12 | 12 | 0 | 0 |
| performance_notes | archive | 0 | 0 | 0 | 0 |
| performance_periods | migrate | 2 | 2 | 0 | 0 |
| permissions | exclude | 9 | 0 | 0 | 9 |
| pipeline_stages | migrate | 6 | 6 | 0 | 0 |
| positions | migrate | 18 | 18 | 0 | 0 |
| project_costs | migrate | 0 | 0 | 0 | 0 |
| project_departments | exclude | 0 | 0 | 0 | 0 |
| project_members | migrate | 0 | 0 | 0 | 0 |
| project_risks | migrate | 0 | 0 | 0 | 0 |
| project_templates | migrate | 7 | 7 | 0 | 0 |
| projects | migrate | 0 | 0 | 0 | 0 |
| quotation_lines | migrate | 0 | 0 | 0 | 0 |
| quotations | migrate | 0 | 0 | 0 | 0 |
| recognition | archive | 2 | 2 | 0 | 0 |
| recommendations | exclude | 8 | 0 | 0 | 8 |
| report_templates | archive | 14 | 14 | 0 | 0 |
| reports | archive | 12 | 12 | 0 | 0 |
| resignations | archive | 0 | 0 | 0 | 0 |
| review_discussions | archive | 0 | 0 | 0 | 0 |
| role_permissions | exclude | 11 | 0 | 0 | 11 |
| roles | exclude | 12 | 0 | 0 | 12 |
| salary_components | archive | 0 | 0 | 0 | 0 |
| sales_targets | migrate | 0 | 0 | 0 | 0 |
| saved_views | exclude | 0 | 0 | 0 | 0 |
| schema_versions | exclude | 15 | 0 | 0 | 15 |
| seniorities | migrate | 5 | 5 | 0 | 0 |
| services | migrate | 7 | 7 | 0 | 0 |
| sessions | exclude | 5 | 0 | 0 | 5 |
| settings | migrate | 19 | 19 | 0 | 0 |
| survey_receipts | archive | 6 | 6 | 0 | 0 |
| survey_responses | archive | 6 | 6 | 0 | 0 |
| surveys | archive | 1 | 1 | 0 | 0 |
| task_comments | migrate | 0 | 0 | 0 | 0 |
| task_dependencies | migrate | 0 | 0 | 0 | 0 |
| tasks | migrate | 36 | 36 | 0 | 0 |
| team_access | migrate | 0 | 0 | 0 | 0 |
| teams | migrate | 6 | 6 | 0 | 0 |
| termination_requests | archive | 0 | 0 | 0 | 0 |
| time_records | migrate | 0 | 0 | 0 | 0 |
| training_attendance | archive | 0 | 0 | 0 | 0 |
| users | migrate | 12 | 12 | 0 | 0 |
| vendor_bills | migrate | 0 | 0 | 0 | 0 |
