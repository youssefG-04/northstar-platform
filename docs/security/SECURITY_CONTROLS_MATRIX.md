# Security controls matrix

This is the index from the brief's Phase Eight requirements to controls, enforcement points, verification and release.

- Threat IDs (TM-xx) are in [THREAT_MODEL.md](THREAT_MODEL.md).
- Test IDs (ST-xx) are in [SECURITY_TEST_PLAN.md](SECURITY_TEST_PLAN.md).
- Design details are in [../architecture/SECURITY_ARCHITECTURE.md](../architecture/SECURITY_ARCHITECTURE.md) and [../architecture/MULTI_TENANCY_DESIGN.md](../architecture/MULTI_TENANCY_DESIGN.md).

| Brief requirement | Control ID | Control | Enforcement point | Verified by | Rel | Threats |
| --- | --- | --- | --- | --- | --- | --- |
| Secure authentication | SC-01 | Argon2id; breached-password check; MFA (TOTP, passkeys) mandatory for privileged roles and class holders; step-up for sensitive actions; accessible authentication (no CAPTCHA puzzles) | django-allauth + policy | ST-AUTHN-01..05 | R0 | TM-09 |
| Session management | SC-02 | Server-side sessions; HttpOnly, Secure, SameSite=Lax; rotation; idle and absolute timeouts; revoke on role change; session list | Auth middleware | ST-AUTHN-06 | R0 | TM-10 |
| Role-based access control | SC-03 | Role templates, permissions, scopes, sensitive classes; SOD-1…9 invariants; guarded template editing | Policy module (`can`, `scope_filter`, `visible_fields`, `sod_check`) | ST-AUTHZ-01..05 | R0/R1 | TM-05/06/07 |
| Tenant isolation | SC-04 | Membership-bound tenant context; transaction-local `set_config`; row-level security forced and failing closed | Middleware, worker base task, PostgreSQL | ST-ISO-01..03/05/06 | R0 | TM-01/02/03 |
| Tenant isolation (references) | SC-05 | Composite tenant FKs | PostgreSQL schema | ST-ISO-04 | R0 | TM-04 |
| Tenant isolation (queries) | SC-06 | SQL-level `scope_filter`; keyset pagination; query budgets | Application services | ST-ISO-01, perf tests | R0 | TM-01 |
| API security | SC-07 | Tenant-bound scoped tokens; Problem Details without internals; ETag/If-Match; idempotency keys; portal router with schema allowlists; webhook HMAC; strict CORS | API layer | ST-API-01, ST-PORTAL-01..03, ST-INT-01 | R0–R2 | TM-08/18/29 |
| Input validation | SC-08 | Pydantic schemas (types, sizes, allowlisted sort and filter); domain invariants; database constraints; parameterized SQL only | API, domain, database | ST-SAST-01, contract tests (schemathesis) | R0 | TM-02 |
| Rate limiting | SC-09 | WAF rules; per IP, identity, membership, tenant and token buckets (Valkey); stricter for login, export, AI and webhooks; job concurrency caps | Edge + middleware + workers | ST-AUTHN-01, ST-DOS-01/02, ST-AI-08 | R0/R1 | TM-09/21/22 |
| Audit logging | SC-10 | Append-only audit events per command (actor, version, reason, before and after with redaction); separate security events; write-once archive | Application services; database grants | ST-AUD-01/02 | R0 | TM-14/28 |
| Encryption in transit | SC-11 | TLS 1.2+ everywhere; HSTS preload; `verify-full` to the database; TLS to Valkey | Edge, clients | ST-WEB-03, ST-IAC-01 | R0 | — |
| Encryption at rest | SC-12 | KMS keys per cell for RDS, S3, snapshots, queues and cache; envelope field encryption for `PERS` identifiers and `HLTH` notes | Infrastructure + application crypto module | ST-IAC-01, unit tests | R0/R1 | TM-07/27 |
| Secrets management | SC-13 | Secrets Manager + KMS; OIDC for CI to AWS (no long-lived keys); secret scanning; no secrets in logs or images | Infrastructure, CI | ST-SEC-01/02 | R0 | TM-26 |
| Secure file uploads | SC-14 | Pre-signed upload, size limits, magic-byte check, quarantine plus malware scan, attachment disposition, signed short-lived downloads, sandboxed parsers | Files module + workers | ST-FILE-01..05 | R0 | TM-15/16 |
| Backup and recovery | SC-15 | PITR, cross-region snapshots within the jurisdiction, write-once logical exports, separate backup account | RDS, S3, AWS Backup | RELIABILITY §6 drills | R0 | TM-27 |
| Disaster recovery | SC-16 | Cell rebuild from IaC; scenarios A–H runbooks; semi-annual full-cell restore | Operations | RELIABILITY §5–6 | R1 | — |
| Vulnerability scanning | SC-17 | SAST (custom + community Semgrep), DAST (ZAP baseline), container and IaC scanning, annual third-party pentest | CI + scheduled | ST-SAST-01/02, ST-DAST-01, ST-IAC-01, ST-PEN-01 | R0–R2 | TM-12/25 |
| Dependency management | SC-18 | Lockfiles; pip-audit and npm audit on every pull request and weekly; Renovate updates; pinned action SHAs; SBOM; review of new dependencies | CI | ST-SCA-01..03 | R0 | TM-25 |
| AI-specific controls | SC-19 | Opt-in; tools through policy; proposals with confirmation; forbidden-tool registry; injection marking; caps | AI module | ST-AI-01..08 | R1 | TM-19/20/22 |
| Operator access | SC-20 | No standing tenant access; break-glass (SOD-7); `ns_maint` time-boxed with alerting; admin behind SSO, MFA and VPN | IAM + operations | ST-OPS-01/02 | R1 | TM-23/24 |
| SSRF and egress | SC-21 | Egress proxy allowlist; private-range deny; outbound timeouts | Network + integrations | ST-SSRF-01..03 | R2 | TM-17 |
| Financial integrity | SC-22 | Immutable issued documents, gap-free numbering, allocation locks, timesheet locks | Domain + database triggers | ST-FIN-01..04 | R1 | TM-13/30 |

## Standards alignment (target: OWASP ASVS 4.x Level 2)

| ASVS chapter | Covered by |
| --- | --- |
| V1 Architecture, design, threat modelling | THREAT_MODEL; ADRs; SDLC gate |
| V2 Authentication | SC-01 |
| V3 Session management | SC-02 |
| V4 Access control | SC-03 to SC-06, SC-20 |
| V5 Validation, sanitization, encoding | SC-08, frontend rules (Trusted Types, sanitizer) |
| V6 Stored cryptography | SC-12, SC-13 |
| V7 Error handling and logging | SC-10, observability rules (no personal data in logs) |
| V8 Data protection | Sensitive classes, retention, export controls |
| V9 Communications | SC-11 |
| V10 Malicious code | SC-17, SC-18 |
| V11 Business logic | SOD invariants, SC-22, abuse cases |
| V12 Files and resources | SC-14 |
| V13 API and web services | SC-07, SC-09 |
| V14 Configuration | IaC scanning, hardened images, headers |

A formal ASVS self-assessment (each requirement marked pass, fail or not applicable, with evidence) is due before the R2 penetration test.

## Legacy Northstar note

These controls apply to the **new** platform. The legacy app remains frozen (ADR-0022).

The Gate 1 recommendation still stands: **if real people use the legacy app before it is replaced**, fix the three gaps listed below. These were not changed in this phase, because source edits were not requested.

- HR can create Owner accounts (TD-04).
- Users cannot change their passwords (TD-05).
- Sales staff can edit service prices (TD-07).
