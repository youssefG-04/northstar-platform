# API specification

- **Style:** REST + OpenAPI 3 (ADR-0019).
- **Source of truth:** the **generated OpenAPI document** from the backend (Django Ninja schemas). This document defines the conventions and the resource catalogue the contract must follow. Endpoint details are completed slice by slice in implementation.
- **Requirement IDs:** see [../product/PRODUCT_REQUIREMENTS.md](../product/PRODUCT_REQUIREMENTS.md).

## 1. Base URLs and versioning

- Each cell has its own origin, for example `https://api.mena-1.<domain>/api/v1`. The SPA resolves its origin through the directory at login (MULTI_TENANCY §2).
- The major version is in the path (`/v1`). Additive changes do not bump the version. Breaking changes get `/v2`, run in parallel with `/v1` for ≥ 12 months for the public API.
- Deprecation uses `Deprecation` and `Sunset` headers, plus a changelog.

## 2. Authentication and tenant binding

| Client | Mechanism |
| --- | --- |
| Staff and portal SPAs | Session cookie (HttpOnly, Secure, SameSite=Lax) + CSRF header on unsafe methods; e-mail and password, no MFA (ADR-0058); step-up for privileged commands (`403` with `code=auth.step_up_required`) |
| Public API / MCP | `Authorization: Bearer <token>`. Tokens are bound to one tenant and one membership-equivalent permission set, have expiry, and are hashed at rest |
| Webhooks (outbound) | We sign with an `X-Northstar-Signature: t=<ts>,v1=<hmac-sha256>` header; the receiver verifies |

The tenant **comes from the session or token binding**. Paths never contain the organization ID. A client-supplied tenant header is rejected if it does not match the binding.

## 3. Request and response conventions

| Topic | Convention |
| --- | --- |
| Format | JSON (UTF-8); `snake_case` fields; IDs are UUID strings |
| Money | `{ "amount_minor": 4500000, "currency": "EGP" }`; never floats |
| Dates and times | `date`: `YYYY-MM-DD`; instants: RFC 3339 UTC (`2026-11-30T09:15:00Z`); durations: integer minutes |
| Bilingual fields | `name: { "en": "...", "ar": "..." }` on read; the same shape on write |
| Localization | `Accept-Language: ar` or `en` controls messages and error titles, never data values |
| Lists | `GET /resources?limit=50&cursor=<opaque>&sort=-created_at&filter[status]=open` → `{ "items": [...], "next_cursor": "...", "has_more": true }`. `limit` ≤ 200; sort and filter keys are allowlisted per resource |
| Single read | `GET /resources/{id}` returns `ETag`. Out-of-scope or unknown IDs → **404** (existence not disclosed) |
| Create | `POST /resources` with `Idempotency-Key` (required for financial documents and imports) → `201` + `Location` |
| Update | `PATCH /resources/{id}` with `If-Match` → `200`, or `412` on version mismatch. Only non-state fields are patchable |
| State changes | **Command endpoints:** `POST /resources/{id}/<verb>`, for example `/invoices/{id}/issue`. `202` + job resource when asynchronous |
| Async jobs | `GET /jobs/{id}` → `{ status: queued, running, succeeded or failed, result_url?, error? }`; SSE at `/jobs/{id}/events` |
| Rate limits | `429` with `Retry-After`; headers `RateLimit-Limit`, `RateLimit-Remaining`, `RateLimit-Reset` |
| Field masking | Fields outside the caller's sensitive classes are **omitted** (not nulled), and are documented as optional in the schema |

## 4. Errors (RFC 9457 Problem Details)

```json
{
  "type": "https://docs.<domain>/errors/invoice.already_issued",
  "title": "This invoice has already been issued.",
  "status": 409,
  "code": "invoice.already_issued",
  "detail": "Issued invoices are immutable. Create a credit note to correct it.",
  "request_id": "01JF…",
  "errors": [ { "field": "lines[2].tax_code_id", "code": "tax_code.inactive" } ]
}
```

Stable `code` families:

| Family | Example codes |
| --- | --- |
| `auth.*` | `unauthenticated`, `step_up_required` (`mfa_required` removed, ADR-0058) |
| `policy.*` | `forbidden`, `sod_violation`, `class_required` |
| `validation.*` | — |
| `state.*` | `invalid_transition` |
| `conflict.*` | `version_mismatch`, `duplicate` |
| `entitlement.*` | `not_in_plan`, `limit_reached` |
| `provider.*` | `einvoice_rejected`, `unavailable` |
| `rate_limited` | — (429 with `Retry-After`: per person and per organization, ST-DOS-01) |
| `busy` | — (503 with `Retry-After`: a statement ran past its timeout and was cancelled, ST-DOS-01) |

Each code has an `en` and an `ar` title.

## 5. Resource catalogue (v1)

**Legend:** `C` create, `R` read/list, `U` patch, `D` delete (only for link records such as dependencies; business records are voided or archived, never deleted), `⚙` command. R = target release.

### Platform and identity

| Resource | Endpoints | R |
| --- | --- | --- |
| Me / session | `GET /me` (identity, membership, locale, capabilities, entitlements), `POST /session/switch-organization`, `POST /auth/*` (allauth flows) | R0 |
| Memberships | `R/C(invite)/U /memberships`; ⚙ `/memberships/{id}/suspend`, `/reactivate`; `PUT /memberships/{id}/roles` (step-up for privileged roles; SOD-2 pending-confirmation state) | R0 |
| Role templates | `R/C/U /role-templates` | R1 |
| Organization and legal entities | `R/U /organization`; `R/C/U /legal-entities` | R0/R1 |
| Policies | `R/C /policies/{kind}/versions` (effective-dated) | R1 |
| Audit | `R /audit-events` (scoped), `R /security-events` (Owner) | R0 |
| Break-glass | `R /support-access-requests`; ⚙ `/{id}/approve`, `/{id}/revoke` | R1 |
| API tokens | `R/C /api-tokens`; ⚙ `/{id}/revoke` | R2 |
| Export | ⚙ `POST /organization/export` → job | R1 |

### CRM and commercial

| Resource | Endpoints | R |
| --- | --- | --- |
| Companies, contacts | `R/C/U /companies`, `/contacts`; ⚙ `/companies/{id}/merge` | R1 |
| Leads | `R/C/U /leads`; ⚙ `/leads/{id}/convert` (L-3) | R1 |
| Opportunities | `R/C/U /opportunities`; ⚙ `/{id}/move-stage`, `/{id}/win`, `/{id}/lose` (`confirmed`, `lost_reason`; L-4) | R1 |
| Activities | `R/C/U /activities`; ⚙ `/{id}/complete` | R1 |
| Services, rate cards, cost rates | `R/C/U /services`, `/rate-cards`, `/cost-rates` (`COST` class) | R1 |
| Proposals | `R/C/U /proposals` (draft only); ⚙ `/{id}/submit`, `/{id}/approve`, `/{id}/return`, `/{id}/new-version`, `/{id}/send`; `GET /{id}/pdf`; `GET /{id}/capacity-check` (R3) | R1 |
| Agreements | `R/C/U /agreements` (draft); ⚙ `/{id}/submit`, `/{id}/approve`, `/{id}/activate`, `/{id}/renew`, `/{id}/terminate` | R1 |
| Change orders | `R/C/U /change-orders`; ⚙ `/{id}/submit`, `/{id}/approve`, `/{id}/apply` | R1 |

### Delivery, resourcing and time

| Resource | Endpoints | R |
| --- | --- | --- |
| Projects | `R/C/U /projects`; ⚙ `/{id}/close` (L-12); `POST /projects/from-template` | R1 |
| Tasks | `R/C/U /tasks`; ⚙ `/{id}/assign`, `/{id}/transition`; `R/C/D /tasks/{id}/dependencies` (cycle check) | R1 |
| Deliverables | `R/C/U /deliverables`; `C /deliverables/{id}/versions`; ⚙ `/{id}/submit-internal-review`, `/{id}/review`, `/{id}/request-client-approval` | R1 |
| Bookings | `R/C/U /bookings`; `GET /capacity?from&to&group_by=person,role,team` | R1 |
| Time entries | `R/C/U /time-entries` (open timesheets only) | R1 |
| Timesheets | `R /timesheets`; ⚙ `/{id}/submit`, `/{id}/approve`, `/{id}/reject`, `/{id}/reopen` (reason) | R1 |

### Finance

| Resource | Endpoints | R |
| --- | --- | --- |
| Tax codes, FX rates | `R/C/U /tax-codes`; `R/C /fx-rates` | R1 |
| Invoice runs | ⚙ `POST /invoice-runs` (scope, period) → job proposing drafts; `R /invoice-runs/{id}` | R1 |
| Invoices | `R/C/U /invoices` (draft); ⚙ `/{id}/issue` (Idempotency-Key; numbering, tax snapshot, e-invoice job), `/{id}/void-draft`, `/{id}/send`; `GET /{id}/pdf`; `R /{id}/einvoice-submissions` | R1 |
| Credit notes | `R/C /credit-notes` (Finance Manager); ⚙ `/{id}/issue` | R1 |
| Payments | `R/C /payments`; ⚙ `/{id}/allocate` (L-14) | R1 |
| Expenses | `R/C/U /expenses`; ⚙ `/{id}/submit`, `/{id}/approve`, `/{id}/reject` | R1 |
| Vendor bills | `R/C/U /vendor-bills` | R2 |

### Results, portal, people, AI and integrations

| Resource | Endpoints | R |
| --- | --- | --- |
| Channel connections | `R/C /channel-connections` (OAuth handoff); ⚙ `/{id}/sync` | R2 |
| Metrics and goals | `GET /results?company_id&from&to&metrics`; `R/C/U /client-goals` | R2 |
| Client reports | `R/C/U /client-reports`; ⚙ `/{id}/draft-with-ai`, `/{id}/publish`; `GET /{id}/pdf` | R2 |
| Portal admin | `R/U /portal-spaces`; `R/C /portal-invitations` | R1 |
| Approval requests | `R /approval-requests` (internal view) | R1 |
| People | `R/C/U /employees` (fields masked by class); `/departments`, `/teams`, `/positions`, `/skills` | R1 |
| Leave | `R/C /leave-requests`; ⚙ `/{id}/approve`, `/{id}/reject`, `/{id}/cancel`; `R /leave-balances` | R1 |
| Evaluations | `R/C/U /evaluation-cycles`, `/evaluations`; ⚙ `/{id}/submit`, `/{id}/approve`, `/{id}/return`, `/{id}/publish`; `C /evaluations/{id}/appeals`; ⚙ `/appeals/{id}/decide` | R3 |
| Approvals inbox | `GET /approvals/inbox` (all pending items for the caller across contexts) | R1 |
| Files | ⚙ `POST /files/upload-intents` → pre-signed POST; `GET /files/{id}` (metadata); `GET /files/{id}/download` → 302 to a signed URL | R0 |
| Comments | `R/C /comments?subject_type&subject_id` (visibility internal or client) | R1 |
| Notifications | `R /notifications`; ⚙ `/notifications/read` | R1 |
| AI | `POST /ai/conversations`, `POST /ai/conversations/{id}/messages` (SSE stream); `R /ai/proposals`; ⚙ `/ai/proposals/{id}/confirm`, `/discard`; `GET /ai/usage` | R1 |
| Automations | `R/U /automations` (built-ins: enable and configure); `R /automation-runs`; `R/C/U` custom rules (R3) | R1 |
| Integrations | `R/C /integrations/connections`; ⚙ `/{id}/test`, `/{id}/disconnect`; `R /integrations/sync-runs` | R1/R2 |
| Webhooks | `R/C/U /webhook-subscriptions`; `R /webhook-deliveries`; ⚙ `/webhook-deliveries/{id}/redeliver` | R2 |
| Dashboards | `GET /dashboards/{role_view}?from&to&compare=previous_period` (read models only) | R1 |

## 6. Example: issue an invoice

```http
POST /api/v1/invoices/0193a1f0-…/issue
Idempotency-Key: 6f1c…
If-Match: "v3"
Accept-Language: ar
```

```http
HTTP/1.1 202 Accepted
ETag: "v4"
{
  "invoice": { "id": "0193a1f0-…", "status": "issued", "number": "INV-EG-2026-000042",
               "issue_date": "2026-11-30", "currency": "EGP",
               "totals": { "subtotal_minor": 7870000, "tax_minor": 1101800, "total_minor": 8971800 },
               "einvoice": { "status": "pending_submission" } },
  "job": { "id": "0193a1f2-…", "kind": "einvoice.submit", "status": "queued" }
}
```

Errors this endpoint can return:

| Status | Code |
| --- | --- |
| 409 | `state.invalid_transition` (already issued) |
| 412 | `conflict.version_mismatch` |
| 403 | `policy.sod_violation` (issue threshold requires another approver) |
| 422 | `validation.*` (missing tax code) |
| 403 | `entitlement.not_in_plan` |

## 7. Webhooks (R2)

- **Envelope:**

  ```json
  { "id": "<event uuid>", "type": "invoice.issued", "occurred_at": "…",
    "organization_id": "…", "data": { … minimal resource snapshot … } }
  ```

- **Event types** mirror the domain events (DOMAIN_MODEL §5), filtered to a published allowlist.
- **Delivery:** at least once; the receiver deduplicates by `id`. Retries back off over 24 h. Endpoints are auto-disabled after sustained failure, and the tenant is notified.
- **Security:** HMAC signature with a timestamp (5-minute tolerance). Outbound requests go through an egress proxy with an SSRF deny-list (private ranges, metadata endpoints).

## 8. Portal API (client users)

- A separate router, `/api/v1/portal/*`, mounted only for Client memberships. It has distinct response schemas (allowlists): no cost, compensation, personal, performance or health fields, no internal comments, no other companies (SOD-8).
- **Endpoints:**
  - `GET /portal/home`
  - `GET /portal/approvals`, ⚙ `/portal/approvals/{id}/decide` (approve or request changes, with comments; bound to `subject_version`)
  - `GET /portal/invoices`, `GET /portal/invoices/{id}/pdf`
  - `GET /portal/results` (published only)
  - `GET /portal/reports/{id}`
  - `R/C /portal/requests`
  - `GET /portal/proposals/{id}`, ⚙ `/accept`
  - `GET /portal/change-orders/{id}`, ⚙ `/approve`
- **Contract test:** the portal OpenAPI schemas must not contain any field tagged with a sensitive class or `internal`. CI fails if they do.

## 9. MCP server (R2)

- Exposes the AI tool registry (BACKEND_ARCHITECTURE §10) over the Model Context Protocol, with bearer-token authentication.
- Tools are the same application queries, plus **proposal-only** commands. Confirmation happens in Northstar, never inside the external client.
- Rate-limited and metered like the AI features.
