# Security architecture

This document covers Phase Eight's design-time security, which the brief requires from the beginning. It builds on:

- [../product/USER_ROLES_AND_PERMISSIONS.md](../product/USER_ROLES_AND_PERMISSIONS.md) (SOD-1…9, sensitive classes);
- [MULTI_TENANCY_DESIGN.md](MULTI_TENANCY_DESIGN.md);
- the ADRs.

It also records how the legacy security findings (Gate 1) are closed.

## 1. Principles

1. **Isolation first.** A cross-tenant leak is the worst-case incident; defenses are layered (MULTI_TENANCY §4).
2. **Least privilege and separation of duties by default.** Sensitive classes are opt-in. The SOD invariants cannot be disabled.
3. **One enforcement point per concern.** The policy layer handles authorization; row-level security handles tenancy; schemas handle response masking.
4. **Secure defaults, explicit exceptions.** Every exception is audited and time-boxed: break-glass access and the maintenance role.
5. **No secrets or personal data in logs, prompts or URLs.**
6. **Assume breach:** detect, contain, recover. Every critical control has a test or a monitor.

## 2. Trust boundaries

```mermaid
flowchart LR
  subgraph Internet
    B[Browsers: staff / portal]
    X[External API & MCP clients]
    P[Providers: e-invoice, connectors, AI, accounting, email]
  end
  subgraph Cell[Cell VPC]
    E[CloudFront + WAF] --> A[API tasks]
    A --> D[(PostgreSQL RLS)]
    A --> S[(S3 KMS)]
    A --> Q[[SQS]] --> W[Workers]
    W --> D
    W -->|egress proxy allowlist| P
  end
  B --> E
  X --> E
  P -->|signed callbacks| E
  O[Vendor operators] -->|SSO+MFA, VPN, break-glass only| A
```

Boundaries:

- Internet → edge (TLS, WAF, rate limits).
- Edge → API (authentication, CSRF, schema validation).
- API → database (application role without RLS bypass, tenant context).
- Workers → external providers (egress allowlist, credentials per connection).
- Vendor operators → tenant data (break-glass only).

## 3. Threat model (STRIDE, main risks)

| # | Threat | Component | Mitigations | Verification |
| --- | --- | --- | --- | --- |
| T1 | **Cross-tenant data access** (I) through IDOR, a missed filter, a cache, a job, export, search or AI | All | Membership-bound context; row-level security that fails closed (S1.1); composite FKs (S1.8/S1.9); policy `scope_filter`; per-tenant cache keys; tenant-bound tokens | Isolation suite (MULTI_TENANCY §9); runtime empty-context monitor |
| T2 | Privilege escalation inside a tenant (E). For example the legacy hole where HR could create an Owner account (TD-04) | IAM | SOD-2 (only an Owner grants privileged roles; a second Owner confirms); SOD-3 (cannot grant what you don't hold); step-up re-authentication; notifications to all Owners | Negative tests per SOD rule; matrix tests |
| T3 | Account takeover (S) | Authentication | Argon2id hashing; breached-password check; no MFA (ADR-0058: an accepted risk); rate limits and lockout with backoff; session revocation; new-device alerts | Auth test suite; penetration test |
| T4 | CSRF and XSS (T/E) | SPA and API | SameSite cookies plus CSRF header; strict CSP with Trusted Types; no raw HTML except the sanitizer; output encoding | DAST, CSP violation reporting |
| T5 | Tampering with financial records (T) | Finance | Immutable issued documents (trigger plus domain); credit notes only; gap-free numbering under lock; append-only audit; idempotency | Rule tests L-13, L-14; database trigger tests |
| T6 | Repudiation of approvals (R) | Approvals and portal | Decisions bound to the exact version; actor, time, IP and user agent stored; append-only audit; client approvals stored with identity | Audit completeness tests |
| T7 | Malicious uploads (T/E) | Files | Size limits; magic-byte checks; malware scan before availability; served as attachments with `nosniff`; no server-side rendering of untrusted Office formats outside sandboxed workers | Upload test corpus (EICAR, polyglots) |
| T8 | SSRF through webhooks or connector URLs (I/E) | Integrations | Egress proxy with allowlist; deny private ranges and the metadata endpoint; DNS-rebinding protection; no user-controlled URLs except webhook endpoints, which are validated | SSRF test cases |
| T9 | Prompt injection and AI data exfiltration (I/E) | AI | Tools run as the user through the policy layer; forbidden actions are not registered; writes are proposals that need confirmation; untrusted content is marked; output schemas; no tool can fetch arbitrary URLs; per-tenant opt-in; minimization | AI red-team suite (legacy injection tests extended) |
| T10 | Secrets leakage (I) | Platform | Secrets Manager and KMS; no secrets in the repository or images (secret scanning); short-lived database credentials for maintenance | CI secret scan; audit of IAM |
| T11 | Denial of service and noisy neighbours (D) | Edge, API, jobs | WAF rate rules; per-tenant limits; statement timeouts; queue caps; autoscaling limits | Load and fairness tests |
| T12 | Insider or vendor-operator misuse (I/E) | Operations | No standing tenant-data access; break-glass is tenant-approved, time-boxed, read-only by default and visible to the tenant (SOD-7); maintenance role use alerts the security log | Access reviews; alert tests |
| T13 | Supply-chain compromise (T) | CI/CD | Pinned dependencies; audit scanning; signed images; SBOM; protected branches; least-privilege CI tokens (OIDC to AWS) | CI policy checks |
| T14 | Data residency breach (I) | Integrations, AI, backups | Cell model; backups copied only within the permitted jurisdiction; subprocessor register; AI opt-in with disclosure | Configuration audits per cell |

## 4. Authentication and session security

- **Mechanism:** django-allauth (ADR-0013); Argon2id; breached-password check (k-anonymity range API or an offline list).
- **No second factor** (ADR-0058, 19 Dec 2026, the product owner's decision): everyone signs in with e-mail and password. Until then MFA was mandatory for privileged roles, `COMP` and `HLTH` holders and vendor operators; those keep the shorter idle session below.
- **Sessions:**
  - Server-side, idle timeout 30 min for privileged roles, `COMP` and `HLTH` holders and support (configurable) and 8 h otherwise; absolute 12 h.
  - Rotated on login and privilege change; revoked on role change or suspension (as the legacy did).
- **Step-up re-authentication** (within 5 min) for: privileged grants, data export, break-glass approval, API-token creation, ownership transfer and bank or payment settings.
- **API tokens:** random at least 32 bytes, shown once, hashed (SHA-256 with server pepper), scoped, expiring at most 1 year, revocable, with usage logged.

## 5. Authorization

- **Policy module** (ADR-0014): `can`, `scope_filter`, `visible_fields`, `sod_check`. Every application service calls it, and an architecture test verifies this.
- **Sensitive classes:**

  | Class | Controls |
  | --- | --- |
  | `COMP` | Field masking; never in AI prompts unless the feature requires it and the user holds the class |
  | `PERS` | Field-level encryption for identifiers (national ID, bank account) |
  | `HLTH` | Encrypted; HR plus the person only |
  | `PERF` | Visibility per evaluation state (SOD-4) |
  | `COST` | Role cost rates only; individual pay is never exposed |

- **Separation-of-duties checks** are central. The database adds backstops for self-approval (DATABASE_ARCHITECTURE §3).
- **The portal** has a separate router and allowlisted schemas (API_SPECIFICATION §8).

## 6. Data protection

| Data | At rest | In transit | Extra |
| --- | --- | --- | --- |
| Database | RDS encryption with a per-cell KMS key | TLS 1.2+ (enforced `sslmode=verify-full`) | Row-level security; column encryption for `PERS` identifiers and `HLTH` notes (envelope encryption with KMS data keys; decrypted only in the service that holds the class) |
| Files | S3 SSE-KMS; versioning; public access blocked | TLS; 5-minute signed URLs | Malware scan; content-type enforcement |
| Backups | Encrypted snapshots; cross-region copy within the jurisdiction | — | Quarterly restore drills |
| Cache | Encryption in transit and at rest | TLS | No `COMP`, `PERS` or `HLTH` values cached |
| Logs and traces | Managed provider with encryption | TLS | No personal data or payloads; scrubbing middleware; IDs only |
| AI prompts | Provider retention per contract (no training) | TLS | Minimization; opt-in; usage audit |

**Key management:**

- Per-cell KMS keys, with rotation enabled.
- Envelope encryption for field-level encryption.
- Separation of duties on key administration: vendor security role, not developers.

## 7. Application and API security

- **Input:** Pydantic schemas with strict types and size limits; allowlisted sort and filter keys; no dynamic SQL from input (ORM or parameterized only).
- **Output:** Problem Details without internal data; field masking; `Cache-Control: no-store` on authenticated responses (as the legacy did).
- **Headers** (staff and portal):
  - HSTS (preload);
  - CSP with `default-src 'self'`, Trusted Types and `frame-ancestors 'none'`;
  - `X-Content-Type-Options: nosniff`;
  - `Referrer-Policy: same-origin`;
  - `Permissions-Policy`, limited to what is required (camera for receipt capture, opt-in).
- **CORS:** none for the SPAs, because they are same-origin. The public API is token-based with no cookies, and allows CORS only for registered origins if needed.
- **Rate limiting:** per IP, identity, membership, tenant and token, with stricter buckets for login, exports, AI and webhooks.
- **CSV and Excel export:** formula-injection neutralization (as the legacy did).

## 8. Secure software development lifecycle

| Stage | Control |
| --- | --- |
| Design | Threat model update per new context or integration; abuse cases added to the rule catalogue |
| Code | Code review with a security checklist (tenancy, policy, SOD, masking); lint rules (no `SET` without `LOCAL`, no raw HTML, no unscoped queries) |
| CI | SAST (Semgrep with custom rules), dependency audit, secret scan, image scan, IaC scan (tfsec or checkov), isolation and SOD suites, contract tests (ADR-0011) |
| Pre-release | DAST against staging (OWASP ZAP baseline); performance and fairness tests |
| Periodic | Third-party penetration test before GA and annually; quarterly access reviews; dependency update cadence (weekly automated, monthly review) |
| Target standard | OWASP ASVS Level 2 (NFR-SEC-04) |

## 9. Privacy and compliance

| Area | Design response |
| --- | --- |
| **Egypt PDPL** (Law 151/2020; executive regulations Nov 2025; transfer licence or permit; enforcement about Nov 2026) | Legal opinion is on the critical path (FINAL_TECHNOLOGY_DECISIONS §4.1). Cell choice (`mena-1` UAE vs `eg-1` in-country). Data processing agreement with tenants (tenant = controller, Northstar = processor). Records of processing. Breach-notification runbook |
| **Saudi PDPL** | `ksa-1` in-Kingdom cell; transfer risk assessment for any cross-border flow (AI, email, connectors); data processing agreement |
| **GDPR** (EU clients' data processed by agencies) | Data processing agreement; standard contractual clauses for transfers; `eu-1` cell option |
| **Data subject rights** | Per-person export (HR data) and erasure workflows for staff and contacts, subject to legal retention (financial records retained, with personal data minimized where possible) |
| **Retention** | Tenant policies with legal minimums (DATABASE_ARCHITECTURE §8) |
| **Subprocessor register** | Hosting (AWS), AI providers, e-invoicing providers, connector partner, email, error tracking, observability, e-signature, payments. Published with locations; tenants notified of changes |
| **Privacy by design** | Sensitive classes; minimization in AI; anonymous and aggregate patterns from the legacy (survey suppression) if engagement features return |

## 10. Logging, monitoring and incident response

- **Security events** (FR-AUD-02): logins, failed authorization bursts, privileged grants, break-glass, maintenance-role use, API-token creation, export requests, empty-tenant-context statements. These stream to alerting.
- **Detection rules:**
  - impossible travel and new-device logins for privileged users;
  - mass export;
  - repeated 403/404 enumeration;
  - webhook-endpoint changes followed by exports;
  - AI usage spikes.
- **Incident response runbook:** triage → contain (revoke sessions and tokens, disable integrations, freeze the tenant) → eradicate → recover → notify (tenant within contractual SLA; regulators per law, for example the 72 h-type obligations where applicable) → post-incident review.
- **Forensics:** audit and security logs are immutable (append-only, retention ≥ 1 year online, archived per policy).

## 11. Backup and disaster recovery

- RPO ≤ 15 min, RTO ≤ 4 h per cell (NFR-REL-01). Point-in-time recovery plus snapshots (DATABASE_ARCHITECTURE §8).
- Infrastructure is reproducible from OpenTofu. Secrets can be restored from managed backups.
- Disaster-recovery drills twice a year, including restoring into a clean account and verifying tenant isolation after restore.

## 12. Legacy findings closed by this design

| Gate 1 finding | Closure |
| --- | --- |
| TD-01 No tenancy; start-up data mutation | Cells, row-level security, composite FKs; migrations only in CI/CD |
| TD-03 Whole-table authorization filtering | `scope_filter` in SQL; query budgets (S2.1–S2.5) |
| TD-04 HR could create Owner accounts | SOD-2, SOD-3, step-up, Owner notifications |
| TD-05 No password change, reset or MFA; in-memory throttle; sessions never purged | allauth flows (MFA added, then removed by ADR-0058), Valkey rate limits, session expiry and cleanup jobs |
| TD-06 Hard-coded roles | Role templates, permissions, scopes; matrix tests |
| TD-07 Sales could edit prices | `services` and `rate_cards` writable only by Admin, Owner and Finance Manager (USER_ROLES §6) |
| TD-08 Identity tied to employment | Identity, membership and employee profile separated; client and contractor memberships |
| TD-09 Development server, local files, no scanning | ECS, S3 with KMS and scanning, managed services |
| TD-13 `innerHTML` templates | React with Trusted Types and a sanitizer-only HTML path |
| TD-14 Naive time | `timestamptz` and an injected clock |
| TD-17 No deletion or retention | Retention policies, tenant purge, data-subject workflows |

## 13. Residual risks (accepted or open)

| Risk | Status |
| --- | --- |
| Egyptian cross-border hosting before the legal opinion | **Open**: blocks pilots with real personal data |
| AI cross-region inference on Bedrock in the Middle East | Mitigated by opt-in, disclosure and minimization; legal basis to confirm |
| Browser geolocation spoofing (if attendance returns) | Out of scope by default (Gate 3) |
| Owner-level insider with legitimate access | Mitigated by audit, notifications and dual control on privileged grants; cannot be eliminated |
| Third-party provider compromise | Mitigated by least-privilege credentials per connection, egress controls and monitoring; residual |
