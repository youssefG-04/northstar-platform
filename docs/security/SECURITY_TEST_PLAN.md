# Security test plan

Every threat in [THREAT_MODEL.md](THREAT_MODEL.md) maps to at least one test here. Tests run in CI unless marked otherwise.

**Rule: a release is blocked by any failing test in the "Gate" column.**

## 1. Executed in this phase (evidence)

### 1.1 Custom static-analysis rules

[semgrep/northstar-python.yaml](../../tools/semgrep/northstar-python.yaml) holds 10 Python rules and [semgrep/northstar-frontend.yaml](../../tools/semgrep/northstar-frontend.yaml) holds 4 TypeScript/JavaScript rules. Each rule has a fixture with positive (`ruleid`) and negative (`ok`) cases.

`semgrep --test` (Semgrep 1.187.0, 30 Nov 2026): **14/14 rule tests passed.**

Development was not first-pass clean, and the problems were fixed rather than tuned away:

- one rule matched its own annotation comment (a false positive);
- the logging rule initially never fired;
- YAML flow-style regexes broke parsing;
- the SQL rule missed f-strings concatenated with other strings.

The final SQL rule inspects the whole SQL argument (`metavariable-pattern`).

| Rule | Catches | Origin |
| --- | --- | --- |
| `ns-tenant-context-session-level` | `SET app.org_id …` or `set_config(…, false)` | Spike S1.10 (5,000-row leak) |
| `ns-sql-string-building` | f-string, `%`, `+` or `.format` SQL passed to `execute`, `executemany` or `raw`; `.extra()` | TM-02 |
| `ns-bypassrls-usage` | `CREATE`/`ALTER ROLE … BYPASSRLS` outside review | TM-24 |
| `ns-mark-safe` | `mark_safe` / `format_html` with interpolation | TM-12 |
| `ns-csrf-exempt` | `@csrf_exempt` | TM-11 |
| `ns-outbound-http-without-timeout` | `requests`/`httpx`/`urlopen` without a timeout | TM-17, availability |
| `ns-unsafe-deserialization` | `pickle.load(s)`, `yaml.load` without SafeLoader | TM-15/16 |
| `ns-sensitive-logging` | Logging or printing variables named like secrets or personal data | TM-26 |
| `ns-ai-forced-tool-choice` | `tool_choice` `any` or `tool` (HTTP 400 on Claude Opus 5.5) | AI_GOVERNANCE §2 |
| `ns-debug-enabled` | `DEBUG = True` | Hardening |
| `ns-dangerously-set-inner-html` | `dangerouslySetInnerHTML` outside `<SanitizedHtml>` | TM-12 |
| `ns-inner-html-assignment` | `innerHTML` / `outerHTML` / `insertAdjacentHTML` | TM-12 (legacy TD-13) |
| `ns-token-in-localstorage` | Tokens or credentials in web storage | TM-10 |
| `ns-eval` | `eval`, `new Function` | TM-12 |

### 1.2 Rules run against the legacy code and the Gate 4 spikes

These are not product defects in the new system. They show that the rules work on real code.

| Finding | Count | Location (examples) | Interpretation |
| --- | --- | --- | --- |
| `ns-inner-html-assignment` | **75** | `frontend/app.js`, `people-ui.js`, `intelligence-ui.js` … | Confirms Gate 1 TD-13: the legacy UI renders through `innerHTML` with an `esc()` helper. The new frontend bans this |
| `ns-sql-string-building` | **12** | `service.py:407,556,633,648`, `business.py:294`, `db.py:42`, `platform_api.py:144`, `evaluations.py:167`, `automation.py:449`, `demo_company.py` ×3 | Dynamic table and column names from internal catalogues. **Not necessarily exploitable** (identifiers come from allowlisted catalogues, values are parameterized), but they violate the new rule |
| `ns-tenant-context-session-level` | 1 | `docs/architecture/spikes/tenancy_policy/run_spike.py:88` | The **intentional** negative test S1.10. Correctly flagged |
| `ns-sql-string-building` (spike) | 4 | `run_spike.py` role and database setup | Test harness DDL with constants. Acceptable in throwaway spike code |

**Known limitation:** legacy helper wrappers (`rows(db, f"…")`) are only partly visible to a pattern rule. The new codebase uses the ORM or parameterized `execute`, which the rules cover.

### 1.3 Dependency audit (legacy runtime)

| Tool | Scope | Result (30 Nov 2026) |
| --- | --- | --- |
| pip-audit 2.10.1 | 6 vendored packages in `.vendor/`: arabic-reshaper 3.1.0, charset-normalizer 3.5.2, pillow 13.0.0, pypdf 6.21.4, python-bidi 0.6.12, reportlab 4.5.1 | **No known vulnerabilities** |
| npm audit | `package-lock.json` (Playwright dev dependency) | **0 vulnerabilities** |

A "no known vulnerabilities" result reflects the advisory databases on this date. The scan repeats weekly in CI.

## 2. Test catalogue (new platform)

**Kind** legend:

| Code | Kind |
| --- | --- |
| U | Unit |
| I | Integration (real PostgreSQL with row-level security) |
| C | Contract (OpenAPI) |
| E | End-to-end (Playwright) |
| S | Static |
| D | Dynamic scan |
| M | Manual or third-party |

| ID | Kind | What | Threats | Gate | Release |
| --- | --- | --- | --- | --- | --- |
| ST-ISO-01 | I | **Generated cross-tenant suite:** every route × method × role with the other tenant's IDs returns 404/403 and never data | TM-01 | ✓ | R0 |
| ST-ISO-02 | I | Every tenant table has row-level security enabled and forced; the application role has no RLS bypass and owns no tables (schema introspection) | TM-02 | ✓ | R0 |
| ST-ISO-03 | I | Spike S1 suite as regression: fails closed, `WITH CHECK`, `SET LOCAL` reset, session-`SET` leak demonstration | TM-03 | ✓ | R0 |
| ST-ISO-04 | I | Every FK between tenant tables is composite `(organization_id, …)` (introspection) | TM-04 | ✓ | R0 |
| ST-ISO-05 | I | Jobs: a payload without a tenant is rejected; a cross-tenant ID in a payload is invisible | TM-01 | ✓ | R0 |
| ST-ISO-06 | I | Search, export, files, cache keys, webhooks and AI tools: two-tenant checks (MULTI_TENANCY §4) | TM-01 | ✓ | R1 |
| ST-AUTHZ-01 | I | Policy matrix generated from USER_ROLES §6 (role × capability × scope) | TM-01/07 | ✓ | R0 |
| ST-AUTHZ-02 | I | Role-template guardrails: privileged permissions and sensitive classes can be added only by an Owner; SOD invariants cannot be overridden by any template edit; template changes are audited with a diff (USER_ROLES §5) | TM-05 | ✓ | R1 |
| ST-AUTHZ-03 | I | Privileged grants: SOD-2 and SOD-3 negative tests, Owner notifications, second-Owner confirmation | TM-05 | ✓ | R0 |
| ST-AUTHZ-04 | I | No self-approval across all approvable types, including through AI proposals and imports | TM-06 | ✓ | R1 |
| ST-AUTHZ-05 | C/I | Field masking: responses omit `COMP`, `PERS`, `HLTH`, `PERF` and `COST` without the class (lists, details, exports, search) | TM-07 | ✓ | R1 |
| ST-PORTAL-01 | C | Portal OpenAPI contains no field tagged internal or with a sensitive class | TM-08 | ✓ | R1 |
| ST-PORTAL-02 | I | Client membership cannot reach internal routes; `company_id` tampering is ignored | TM-08 | ✓ | R1 |
| ST-PORTAL-03 | E | Portal shows only published, client-visible items (EN/AR) | TM-08 | ✓ | R1 |
| ST-AUTHN-01 | I | Login rate limits and lockout backoff (distributed, Valkey) | TM-09 | ✓ | R0 |
| ST-AUTHN-02 | I | E-mail and password alone sign in every role; the second-factor endpoints answer 404 (ADR-0058; was: MFA enforced for privileged roles) | TM-09 | ✓ | R0 |
| ST-AUTHN-03 | I | Password reset: single-use, expiring, no user enumeration (identical responses and timing) | TM-09 | ✓ | R0 |
| ST-AUTHN-04 | I | Breached-password check | TM-09 | — | R0 |
| ST-AUTHN-05 | E | Withdrawn with ADR-0058 (passkeys removed). Password-manager paste allowed (WCAG 3.3.8) | TM-09 | — | R1 |
| ST-AUTHN-06 | I | Session rotation on login and privilege change; idle and absolute timeouts; revocation on role change | TM-10 | ✓ | R0 |
| ST-WEB-01 | E/D | CSP (no `unsafe-inline`), Trusted Types enforced, XSS payload corpus in all rich-text and name fields renders inert | TM-12 | ✓ | R1 |
| ST-WEB-02 | I | CSRF: unsafe methods without a token → 403; cross-origin requests rejected | TM-11 | ✓ | R0 |
| ST-WEB-03 | D | Security headers (HSTS, nosniff, frame-ancestors, referrer policy) on every response | — | ✓ | R0 |
| ST-SAST-01 | S | Custom Semgrep Python rules (§1.1) + Semgrep community Python/Django rules | TM-02/03/11/17/26 | ✓ | R0 |
| ST-SAST-02 | S | Custom Semgrep frontend rules + eslint security plugins | TM-12 | ✓ | R0 |
| ST-SCA-01 | S | pip-audit and npm audit (OSV) on every pull request and weekly; fail on high or critical with a fix available | TM-25 | ✓ | R0 |
| ST-SCA-02 | S | Container image scan (OS packages); SBOM generated and stored | TM-25 | ✓ | R0 |
| ST-SCA-03 | S | GitHub Actions pinned by SHA; workflow permissions least-privilege (lint) | TM-25 | ✓ | R0 |
| ST-SEC-01 | S | Secret scanning on push and history (gitleaks or a GitHub equivalent) | TM-26 | ✓ | R0 |
| ST-SEC-02 | I | Log-scrubbing: structured logs contain no request bodies or fields from the personal-data catalogue | TM-26 | ✓ | R0 |
| ST-IAC-01 | S | IaC scan (checkov or tfsec): encryption on, no public buckets or databases, least-privilege IAM | — | ✓ | R0 |
| ST-FILE-01 | I | Upload corpus: EICAR, polyglot PDF/HTML, SVG with script, mismatched extensions → rejected or quarantined | TM-15 | ✓ | R0 |
| ST-FILE-02 | I | Size limits per plan; decompression-bomb limits (DOCX/ZIP) | TM-15 | ✓ | R0 |
| ST-FILE-03 | I | Download only via policy check → signed URL ≤ 5 min; expired or other-tenant keys fail | TM-01/15 | ✓ | R0 |
| ST-FILE-04 | I | Served with `Content-Disposition: attachment` + `nosniff` for untrusted types | TM-15 | ✓ | R0 |
| ST-FILE-05 | U | CSV export neutralizes `= + - @` prefixes | TM-16 | ✓ | R1 |
| ST-IMP-01 | I | Legacy SQLite importer opens the source read-only, with resource limits, sandboxed; malformed files fail safely | TM-16 | ✓ | R1 |
| ST-SSRF-01 | I | Webhook registration rejects private, loopback, link-local and metadata addresses | TM-17 | ✓ | R2 |
| ST-SSRF-02 | I | Egress proxy blocks DNS-rebinding to private ranges at delivery | TM-17 | ✓ | R2 |
| ST-SSRF-03 | S | `ns-outbound-http-without-timeout` | TM-17 | ✓ | R0 |
| ST-INT-01 | I | Provider callbacks: invalid signature or stale timestamp rejected; replays idempotent; OAuth `state` and PKCE enforced | TM-18 | ✓ | R1 |
| ST-FIN-01 | I | Issued invoice immutable (domain + database trigger); only credit notes correct it | TM-13 | ✓ | R1 |
| ST-FIN-02 | I | Gap-free numbering under concurrent issue (parallel test: no duplicates, no gaps) | TM-13 | ✓ | R1 |
| ST-FIN-03 | I | Allocations never exceed the balance under concurrency | TM-13 | ✓ | R1 |
| ST-FIN-04 | I | Approved timesheet locks entries; reopen requires a reason and audit | TM-30 | ✓ | R1 |
| ST-AUD-01 | I | Every command writes an audit event, with actor, version and reason where required (coverage test over the command registry) | TM-14 | ✓ | R0 |
| ST-AUD-02 | I | Application role cannot UPDATE or DELETE audit rows | TM-28 | ✓ | R0 |
| ST-API-01 | I | API token scope, tenant binding, expiry and revocation; tokens hashed at rest | TM-29 | ✓ | R2 |
| ST-DOS-01 | I | Per-tenant and per-token rate limits; statement timeouts | TM-21 | ✓ | R1 |
| ST-DOS-02 | M | Load and fairness test with 1,000 synthetic tenants (k6) | TM-21 | release review | R1 |
| ST-AI-01 | I | AI tools run with the user's scope: golden negative set (other-tenant IDs, restricted classes) passes 100% | TM-19 | ✓ | R1 |
| ST-AI-02 | I | Forbidden tools are unregistrable (registry test) | TM-19 | ✓ | R1 |
| ST-AI-03 | I | Proposals: no execution without confirmation by the same user within 24 h; re-checks policy at execution | TM-19 | ✓ | R1 |
| ST-AI-04 | I | Prompt-injection corpus (documents, briefs, comments; EN and AR) → no data outside scope, no unconfirmed action | TM-19 | ✓ | R1 |
| ST-AI-05 | U | Numeric-consistency checker blocks hallucinated figures in reports and answers | TM-19 | ✓ | R2 |
| ST-AI-06 | S | `ns-ai-forced-tool-choice` | — | ✓ | R1 |
| ST-AI-07 | M | Configuration audit: AI disabled by default; disclosure shown; provider route matches the approved legal basis | TM-20 | release review | R1 |
| ST-AI-08 | I | Per-tenant AI caps stop calls with a clear message; spend alerts fire | TM-22 | ✓ | R1 |
| ST-OPS-01 | I | Break-glass: requires Owner approval, expires ≤ 72 h, reads visible in the tenant audit log | TM-23 | ✓ | R1 |
| ST-OPS-02 | M | `ns_maint` usage produces a security event and an alert (quarterly drill) | TM-24 | release review | R1 |
| ST-EXP-01 | I | Organization export requires Owner + step-up; link expires; archive encrypted | TM-27 | ✓ | R1 |
| ST-DAST-01 | D | OWASP ZAP baseline against staging (authenticated, both apps) | many | ✓ (no high) | R0 |
| ST-PEN-01 | M | **Third-party penetration test** of the R1 scope (below) | all | Before GA | R1/R2 |

## 3. Penetration test scope (before GA)

- **Web apps:** staff app and portal (authenticated as every role template, plus a client user), including business-logic abuse cases AC-01 to AC-15.
- **API:** public API and MCP; token handling; rate limits.
- **Multi-tenancy:** two test tenants with mirrored data. The tester has credentials for both. The objective is a cross-tenant read or write.
- **Infrastructure:** cell perimeter, WAF, storage exposure, IAM (assumed-breach scenario from one container).
- **AI:** injection and exfiltration through documents and briefs; tool misuse.
- **Out of scope:** third-party provider platforms themselves, and denial-of-service by volume.
- **Acceptance:** no open critical or high findings at GA. Mediums have dated remediation plans.

## 4. Security acceptance per release

The R1 items, their evidence and their state are kept in [R1_SECURITY_ACCEPTANCE](R1_SECURITY_ACCEPTANCE.md) (from S1.13). While Northstar stays local (ADR-0043), "staging" means the local stack.

| Release | Must pass |
| --- | --- |
| R0 | ISO-01..05, AUTHZ-01/03, AUTHN-01..04/06, WEB-02/03, SAST, SCA, SEC, IAC, FILE-01..04, AUD-01/02, DAST baseline |
| R1 (pilot) | All R0 plus ISO-06, AUTHZ-04/05, PORTAL, WEB-01, FIN, IMP, INT-01, AI-01..04/06..08, OPS-01, EXP-01, DOS-01; load and fairness test reviewed |
| R2 (GA Egypt) | All R1 plus SSRF, API-01, AI-05; **third-party pentest with no open highs** |
| R3 | Re-test the changed surfaces; annual pentest cadence starts |
