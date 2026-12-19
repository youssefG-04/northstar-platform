# R1 security acceptance (pilot)

What [SECURITY_TEST_PLAN](SECURITY_TEST_PLAN.md) §4 asks before the pilot (G-REL-3), and what proves each item. Started with S1.13 part 1 on 12 Dec 2026, and updated by each later part of S1.13.

Since 8 Dec 2026 Northstar runs only on this Mac (ADR-0043). "Staging" in the plan therefore means the local stack (`make up`, `vite preview` builds), until hosting is approved.

**State:**
- **Pass:** an automated test proves it, and it runs in every gate.
- **Pass (local):** as Pass, against the local stack instead of staging.
- **Partial:** the code's part passes; the named part is still open.
- **Open:** a later part of S1.13 delivers it.
- **N/A in R1:** nothing in R1 has the surface the item tests; the row says when it applies.

## R0 items (carried into R1)

| Item | State | Evidence |
| --- | --- | --- |
| ISO-01..05 | Pass | `test_isolation_generated.py` (every route × method × role with the other tenant's ids), `test_rules_tenancy.py` (R-1 to R-5), `test_pooler_isolation.py`, `test_worker.py`, `test_architecture.py` |
| AUTHZ-01, AUTHZ-03 | Pass | `test_policy_matrix.py`; `test_rules_iam.py` (SOD-2, SOD-3, self-grant) |
| AUTHN-01..04, 06 | Pass | `test_authn.py` (login limits and lockout, e-mail and password alone (ADR-0058), reset, breached passwords, sessions) |
| WEB-02, WEB-03 | Pass (local) | CSRF: `test_ST_AUTHN_06_csrf_enforced_on_unsafe_methods`. Headers: the API's in `test_health.py` and `test_files.py`; the apps' from `tools/security-headers.mjs` (with `Permissions-Policy` and `Cross-Origin-Opener-Policy` since S1.13 part 2), the policy checked by `security.spec.ts` and the headers by `make dast`. HSTS is set at the edge only (no TLS locally) |
| SAST-01, SAST-02 | Pass | `make semgrep` (14 custom rules, with their self-test) in the gate and in CI; eslint |
| SCA-01 | Pass | `make backend-audit` (pip-audit) in the gate; pip-audit and `pnpm audit` in CI |
| SCA-02 | **Pass (new)** | `make image-scan` (a release check): the backend image and both apps' nginx images, no fixable high or critical vulnerability, and a CycloneDX SBOM each in `.local/sbom`. The first scan found distribution packages behind their security updates and pip's bundled libraries: both images now apply the updates at build, and pip is removed (ADR-0053) |
| SCA-03 | Pass | `make iac-scan` fails on any action not pinned by a full commit SHA, and actionlint checks the workflows. Both workflows default to `contents: read` |
| SEC-01 | Pass | gitleaks in CI, and twice after every push (history, and the tree as committed) |
| IAC-01 | **Pass (new)** | `make iac-scan` in every gate: `tofu fmt -check`, Trivy's configuration scan (medium and above; accepted findings with reasons in `infra/.trivyignore.yaml`), hadolint. The tasks' outbound rule was narrowed to HTTPS and SMTP. `tofu validate` passed for the network module, staging, production and bootstrap on 12 Dec 2026, by hand: the provider download is too large for every gate. Nothing of it is deployed (ADR-0043) |
| FILE-01..04 | Pass | `test_files.py` (upload corpus, size and bomb limits, signed links of at most 5 minutes, attachment and nosniff) |
| AUD-01 | **Pass (new)** | `tests/audit_coverage.py`: the whole backend suite is watched, and an API command that changes data without an audit event fails the gate. The first measurement found 12 such commands, now audited; 7 routes are listed as not audited, each with its reason |
| AUD-02 | Pass | `test_kernel.py`: the application role cannot update or delete audit rows |
| SEC-02 | **Pass (new)** | `test_logs.py`: database errors, tracebacks and messages are logged without e-mail addresses, phone and identity numbers, or the values in a constraint error (`kernel/logs.py`) |
| DAST baseline | **Pass (local), new** | `make dast` (release check): ZAP's passive baseline, signed in, against the staff app (Owner), the portal (client user) and the API's contract. 12 Dec 2026: no high or medium alert; low alerts fixed or accepted (ADR-0053, S1.13 decision 18) |

## R1 items

| Item | State | Evidence |
| --- | --- | --- |
| ISO-06 | Pass | Search, lists and details: the generated suite. Export: `test_export.py` (the archive holds the organization's records only). Files: `test_ST_FILE_03_other_tenants_cannot_reach_a_file`. Cache keys: **`test_ST_ISO_06_every_cache_key_names_its_organization` (new)**. AI tools: `test_tools_follow_the_persons_permissions`. Webhooks: none in R1 (R2) |
| AUTHZ-04 | Pass | SOD-1: `test_SOD_1_nobody_approves_their_own_expense`, `test_SOD_1_the_database_refuses_a_self_decided_step` (leave), timesheets in `test_time.py`, SOD-5 in `test_billing.py`. AI proposals run as the person who confirms them, through the same use cases (`test_each_write_tool_works_through_its_own_service`). Imports approve nothing: imported weeks and approvals are "by nobody" (ADR-0051) |
| AUTHZ-05 | Pass | `test_ST_AUTHZ_05_personal_fields_are_omitted_without_PERS_in_details_and_lists`; COST in `test_the_budget_compares_planned_estimates_and_shows_cost_only_with_COST`; COMP in `test_people.py` (evaluations, and so PERF, are R3); the export leaves identity numbers out (ADR-0048) |
| PORTAL-01 | Pass | `test_SOD_8_the_portal_answers_only_with_allowlisted_fields` (every schema the portal returns, field by field) |
| PORTAL-02 | Pass | `test_SOD_8_client_users_have_only_the_portal`, `test_SOD_8_a_client_sees_only_its_own_company` |
| PORTAL-03 | Pass (local) | `portal.spec.ts`, EN and AR, desktop and mobile |
| WEB-01 | **Pass (local), new** | The policy is enforced (it was report-only): no `unsafe-inline` for scripts or styles, Trusted Types required. The browser tests run under it, and any violation fails the run (`support/global-teardown.ts`). `security.spec.ts` puts an XSS corpus in client and contact names and notes (EN and AR) and checks it renders as text. `check:csp` keeps the edge's policy identical. The DAST part is part 2 |
| FIN-01..04 | Pass | `test_L_13_an_issued_invoice_never_changes`, `test_N_5_numbers_have_no_gaps_when_many_invoices_are_issued_at_once`, `test_L_14_payments_at_the_same_moment_never_exceed_the_balance`, `test_N_3_submitted_weeks_are_read_only_and_approved_weeks_locked` and `test_N_3_week_states_and_the_reopen_reason` |
| IMP-01 | **Pass (new)** | `test_legacy_source.py`: the toolkit opens the legacy database read-only (no write of any kind; the file is unchanged), and a malformed, empty or missing file fails safely. The importer reads only a validated, checksummed interchange (`test_N_24_only_a_validated_untouched_interchange_is_read`). There is no sandboxed worker or resource limit, because nobody uploads a legacy file to the app in R1: an operator runs the toolkit on a copy (decision 6) |
| INT-01 | N/A in R1 | No provider calls back into Northstar and there is no OAuth sign-in: the e-invoice provider is simulated and polled (S1.8). Applies with the first real provider |
| AI-01 | Partial | Tools run as the person (`test_tools_follow_the_persons_permissions`, `test_bad_arguments_are_refused_before_anything_runs`). The golden negative set (`make ai-eval`, isolation and restricted subsets) has run only with the rehearsal stand-in; a model run waits for memory on the Mac or a Claude key with approval of the cost |
| AI-02 | Pass | `test_N_15_forbidden_actions_can_never_be_registered` |
| AI-03 | Pass | `test_SOD_6_only_the_person_who_asked_confirms_it_within_a_day`, `test_a_record_changed_since_is_not_overwritten`, `test_the_kill_switch_stops_confirmations` |
| AI-04 | Partial | Planted instructions are flagged and nothing is proposed from them (`test_instruction_like_data_is_flagged_and_secrets_never_leave`, `test_instruction_like_records_are_flagged_to_the_model`); the EN and AR injection subset of `make ai-eval` waits for a model run, as AI-01 |
| AI-06 | Pass | Semgrep `ns-ai-forced-tool-choice` |
| AI-07 | Partial | Off by default, disclosure accepted by the Owner (`test_off_by_default_and_only_the_owner_turns_it_on_with_the_disclosure`); Claude only with its governance rules and a key (`test_the_claude_provider_follows_the_governance_rules`). The release review of the legal basis is part of the pilot sign-off (G-REL-6) |
| AI-08 | **Pass (new)** | Caps: `test_the_monthly_cap_stops_questions_and_unanswered_ones_do_not_count`, `test_reading_needs_ai_on_and_room_under_the_cap`. Spend alerts: **`test_ST_AI_08_the_owners_hear_at_80_and_100_percent_of_the_cap_once_each`** (in the app and by e-mail, EN and AR) |
| OPS-01 | Pass | `test_support_access.py` (SOD-7: Owner approval with step-up, at most 72 hours, every read in the tenant's audit log) |
| EXP-01 | Pass | `test_N_20_only_the_owner_signed_in_recently_may_export`, links of at most 5 minutes, `test_the_archive_is_kept_a_week_then_deleted`. The archive is encrypted at rest by the bucket's encryption in cells; the local SeaweedFS store does not encrypt |
| DOS-01 | **Pass (new)** | `test_limits.py`: 1,200 requests a minute per person and 6,000 per organization (429 with `Retry-After`; never blocks when Valkey is down); statements cancelled after 5 s in a request and 60 s in a job, answered 503 `busy` |
| Load and fairness test reviewed (DOS-02) | **Pass (local), new** | PT-1 to PT-6 met their targets on this Mac ([PERFORMANCE_BASELINE](../quality/PERFORMANCE_BASELINE.md)); PT-4 found three ways one organization could slow the others and ADR-0055 limits them: the assistant three at a time (`test_ST_DOS_02_an_organization_has_its_questions_answered_a_few_at_once`), 4 requests served at once and 8 waiting, in turn (`test_ST_DOS_02_one_organization_has_a_few_requests_served_at_once`, `..._waits_a_moment_for_a_place`, `test_ST_DOS_02_requests_waiting_for_a_place_are_served_in_turn`, `..._never_takes_the_service_down`), one export an hour (`test_ST_DOS_02_at_most_one_export_an_hour`). The rate limits were reviewed and kept. A hosted run at production size waits for hosting |

## What is still open for R1

1. AI-01 and AI-04 with a model: needs memory on the Mac for the local model, or a Claude key and approval of the cost.
2. AI-07's legal-basis review, with the pilot sign-off.
