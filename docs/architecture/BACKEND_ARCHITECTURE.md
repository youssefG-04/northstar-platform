# Backend architecture

- **Stack:** Python, Django (LTS), Django Ninja, PostgreSQL, Celery on SQS, Valkey (ADR-0003, ADR-0005, ADR-0007, ADR-0008).
- **Style:** modular monolith (ADR-0002).
- **Evidence:** the patterns in §4 were proven in [SPIKE_RESULTS.md](SPIKE_RESULTS.md).

## 1. Repository layout (new repository; ADR-0022)

```
northstar/
├─ backend/
│  ├─ northstar/                 # project settings, ASGI/WSGI, celery app, url root
│  ├─ kernel/                    # cross-cutting kernel (no business rules; not named "platform" to avoid shadowing the stdlib module)
│  │  ├─ tenancy_context/        # set_config helper, middleware, worker base task
│  │  ├─ policy/                 # can / scope_filter / visible_fields / sod_check
│  │  ├─ outbox/  idempotency/  audit_writer/  errors/  i18n/  money/  clock/
│  │  ├─ db/                     # migration helpers: enable_tenant_rls, add_tenant_fk, exclusion, immutability
│  │  └─ testing/                # two-tenant fixtures, isolation test generator, query budgets
│  ├─ contexts/                  # one package per bounded context
│  │  ├─ tenancy/ iam/ people/ crm/ commercial/ delivery/ resourcing/ finance/
│  │  ├─ results/ portal/ files/ collab/ approvals/ automation_ai/ integrations/ analytics/ audit/
│  └─ tests/                     # cross-module, contract, isolation, e2e API
├─ frontend/                     # see FRONTEND_ARCHITECTURE
├─ infra/                        # OpenTofu modules per cell, CI/CD, docker
└─ docs/                         # ADRs, runbooks, rule catalogue
```

## 2. Anatomy of a context module

```
contexts/finance/
├─ api/            # Ninja routers + request/response schemas (thin; no business logic)
├─ application/    # commands.py, queries.py — the module's PUBLIC interface
├─ domain/         # entities/value objects, state machines, invariants, domain events (pure Python)
├─ infrastructure/ # Django models (persistence), repositories, provider adapters (e-invoice), tasks
├─ policies.py     # permission declarations + scope rules registered with kernel.policy
├─ events.py       # published event schemas; consumers.py for subscribed events
├─ ai_tools.py     # tool specs generated from selected queries/commands (no extra logic)
└─ tests/          # domain unit tests (rule IDs), application tests, API tests
```

**Boundary rules** (enforced by import-linter in CI):

- Other modules may import only `contexts.<x>.application` (commands and queries) and `contexts.<x>.events` (schemas).
- `domain` imports nothing from Django or infrastructure.
- `api` calls `application`, never `infrastructure` directly.
- Only `infrastructure` imports Django ORM models. Models of another context are never imported. Joins across contexts happen in read models, or through a query API that returns DTOs.

## 3. Application services

- **Commands** change state, for example:
  - `IssueInvoice(invoice_id, expected_version)`
  - `ApproveTimesheet(timesheet_id, comment)`
  - `ApplyChangeOrder(change_order_id)`

  Each command:
  1. loads the aggregate with `SELECT … FOR UPDATE` where a lock protects an invariant;
  2. calls `policy.can` and `policy.sod_check`;
  3. runs the domain logic;
  4. persists the change;
  5. appends outbox events and an audit event;
  6. returns a DTO.

  One command is one database transaction (§4).
- **Queries** are read-only and return DTOs. List queries **must** take a policy `scope_filter`, a cursor and a limit. They have a query budget asserted in tests (spike S2.5: constant 5 queries per page).
- **The same commands and queries serve every client:** the API, AI tools (as proposals), automations, imports, the MCP server and the portal API (narrowed schemas). There is no second path to data.

## 4. Request pipeline

```mermaid
sequenceDiagram
  participant C as Client
  participant MW as Middleware chain
  participant DB as PostgreSQL
  participant S as Application service
  C->>MW: HTTPS request (session cookie + CSRF, or API token)
  MW->>MW: security headers, request id, rate limit (Valkey), locale
  MW->>MW: authenticate → identity → bound membership (never trust client tenant id)
  MW->>DB: BEGIN, then SELECT set_config('app.org_id', org, true)
  MW->>S: call router → schema validation → service
  S->>S: policy.can / scope_filter / sod_check, then domain invariants
  S->>DB: reads/writes (RLS + composite FKs as backstop)
  S->>DB: INSERT outbox events + audit event
  MW->>DB: COMMIT (tenant setting cleared automatically)
  MW->>C: response (visible_fields masking, ETag, Problem Details on error)
```

- Transactions are explicit, through a `tenant_transaction` middleware. Django's `ATOMIC_REQUESTS` is not used, because it doesn't set the tenant context.
- Long, non-transactional operations do not hold a transaction open; they become jobs. Examples are AI generation and provider calls. This preserves the legacy lesson of not holding the write lock during external calls.
- ASGI is used for AI streaming responses. The streaming phase holds no database transaction; tool calls open short tenant transactions of their own.

## 5. Domain modelling

- **State machines** are declared per aggregate, for example `Invoice: draft → issued → (partially_paid ↔ paid) | void`. Transitions are only possible through named commands (API_SPECIFICATION §5). This fixes the legacy status vocabulary drift (TD-16).
- **Value objects:**
  - `Money(minor, currency)`, with explicit conversion only through `FxRate`;
  - `DateRange`;
  - `Minutes`;
  - `Percentage` (basis points).
- **Invariants** live in the domain layer. Each carries its rule ID from the catalogue (L-13, SOD-1…) and has a unit test named after it. The database constraints listed in DATABASE_ARCHITECTURE §3 are the backstop.
- **Versioned aggregates:**
  - Agreements, proposals and evaluations create new versions. They are never edited after approval or publication.
  - Corrections go through change orders, credit notes or reevaluation versions.

## 6. Validation and errors

| Layer | Validates | Failure |
| --- | --- | --- |
| API schema (Pydantic) | Types, required fields, formats, enumerations, sizes | 422 with field errors |
| Policy | Permission, scope, sensitive class, separation of duties | 403 (or 404 for out-of-scope records, so that existence does not leak) |
| Domain | Business rules and state transitions | 409 / 422, with a stable `code` (for example `invoice.already_issued`, `timesheet.self_approval`) |
| Database | Constraints and row-level security | Mapped to 409, or 500 plus an alert if it was unexpected (a database-only failure means the domain layer missed a rule) |

- All errors are RFC 9457 Problem Details with a localized `title`, a stable `code` and a `request_id`.
- No stack traces or internal values are returned or logged with personal data.

## 7. Concurrency and idempotency

- **Optimistic locking:**
  - Editable aggregates have a `version` column.
  - Responses carry an `ETag`.
  - Updates require `If-Match`; a mismatch returns 412.
- **Pessimistic locks** protect money and sequences: invoice issue (numbering), payment allocation and credit notes.
- **Idempotency:**
  - `Idempotency-Key` is required on create and command endpoints for financial documents, imports and AI-confirmed executions.
  - Jobs carry idempotency keys.
  - Consumers deduplicate on the event ID.

## 8. Events, jobs and scheduling

- **Outbox relay:**
  - Runs as a separate process.
  - Polls with `FOR UPDATE SKIP LOCKED`, publishes to SQS and marks rows published.
  - Ordering is guaranteed per aggregate, through a message group ID on FIFO queues where ordering matters (billing) and standard queues elsewhere.
- **Celery tasks** subclass `TenantTask`, which:
  - validates that the payload carries `organization_id`;
  - opens a tenant transaction;
  - attaches tracing;
  - enforces per-tenant concurrency caps (MULTI_TENANCY §5).
- **Queues:**

  | Queue | Purpose |
  | --- | --- |
  | `default` | General work |
  | `billing` | Invoice runs, period close |
  | `einvoice` | Submissions to e-invoicing providers |
  | `sync` | Connectors and accounting |
  | `ai` | AI generation |
  | `pdf` | WeasyPrint rendering |
  | `export` | Data exports |
  | `notify` | Email and push |

  Each queue has its own dead-letter queue and alarms.
- **Scheduler:** EventBridge Scheduler triggers fan-out tasks, for example "close retainer periods due today" (which enqueues per-tenant jobs) and "send timesheet reminders". Every scheduled job is idempotent per tenant and period.

## 9. Shared platform capabilities

| Capability | Design |
| --- | --- |
| **Approvals engine** | `approval_flows` and `approval_steps` driven by tenant policy (amount thresholds, roles, delegates, SLA). Contexts register approvable subjects. `sod_check` runs centrally (SOD-1). Used by leave, timesheets, expenses, discounts, agreements, invoice thresholds and development plans |
| **Notifications** | Domain events trigger notification rules, which deliver in-app, by email (templated in Arabic and English, per tenant and legal-entity branding) and by push (R2). Digests and per-user preferences |
| **Files** | Upload intent → pre-signed POST → scan job → `available`. Download: policy → 5-minute signed URL (ADR-0009) |
| **Audit writer** | `audit.record(action, entity, before, after, reason)`, called by commands. Sensitive fields are redacted by class before storage |
| **Entitlements** | `entitlements.require(feature)` and `usage.consume(counter, n)` in application services. Plan limits return 402/403 with a code; they are never silently degraded |
| **Clock** | Injected `Clock` (company or legal-entity timezone aware), so date-dependent rules are testable. This fixes the legacy date-fragile test (TD-21) |

## 10. AI module (automation_ai)

- **Tool registry:**
  - Built from the `ai_tools.py` declarations in each context.
  - Each declaration references an application query or command, its JSON schema (derived from the Pydantic schemas), its sensitivity, and a natural-language description.
  - Forbidden actions (SOD-6) are simply not registrable.
- **Agent loop:**
  1. Bounded rounds and calls (from the legacy limits: 4 rounds, 12 calls).
  2. Tools execute as the user, through the policy layer.
  3. Results are minimized and capped in size.
  4. Untrusted text is marked.
  5. Output is validated against a response schema that separates facts, calculations, predictions and recommendations, with sources.
- **Proposals:** a command tool produces a `ai_proposals` row, holding the dry-run result (executed in a rolled-back savepoint) and a 24 h time-to-live. Confirmation runs the real command with the confirming user's rights.
- **Providers:** a `LLMProvider` interface with Anthropic (Bedrock or direct), OpenAI and Gemini adapters. The model per task comes from configuration. Usage is metered per tenant and feature, with hard caps.
- **MCP server (R2):** exposes the same registry over MCP with API-token authentication, so customers' own AI tools get identical permissions.

## 11. Integrations module

- **Provider interfaces:**
  - `EInvoicingProvider` (submit, status, cancel);
  - `MetricsSource` (list accounts, fetch daily metrics);
  - `AccountingSync` (push invoices, credit notes and payments; pull status);
  - `CalendarSource`, `EmailLogger`, `ESignature`, `PaymentLinks`.

  Each has one adapter per vendor.
- **Connections:** credentials live in Secrets Manager, referenced by `integrations.connections`. OAuth refresh runs in a job.
- **Sync:** every external object is mapped in `external_ids`. Syncs are idempotent and incremental (cursor or since-time), and record sync runs with their status for the tenant UI.
- **Outbound webhooks:** HMAC-SHA256 signature, timestamp tolerance, retries with exponential backoff for 24 h, delivery log visible to the tenant. Egress uses an allowlist and SSRF protections (SECURITY_ARCHITECTURE §6).

## 12. Testing strategy (backend)

| Level | What | Tooling |
| --- | --- | --- |
| Domain unit | Every rule ID (L-, D-, A-, E-, SOD-…, new rules) | pytest, fast, no database |
| Application | Commands and queries with a real PostgreSQL (row-level security on), policy matrix, query budgets | pytest-django, factory fixtures, two-tenant fixture |
| API contract | Schemas vs OpenAPI, Problem Details, pagination, ETags, idempotency | schemathesis (property-based) + snapshot of the OpenAPI document |
| Isolation | Generated cross-tenant suite (MULTI_TENANCY §9) | Custom generator over the router registry |
| Architecture | Import boundaries; every endpoint calls policy; every tenant table has row-level security and composite FKs | import-linter + custom checks |
| Integration | Provider adapters against sandboxes or recorded fixtures (e-invoicing sandbox, connector sandbox) | VCR-style cassettes; nightly live sandbox runs |
| Performance | Load tests for NFR-PERF targets; 1,000-tenant fairness test | k6 or Locust in staging |

## 13. Performance rules

- No list without a cursor and limit (maximum 200). No Python-side filtering of authorization (TD-03; R-5).
- Query budget per endpoint, asserted in tests. `select_related` / `prefetch_related` are required for related data in lists.
- Dashboards read **only** from read models (ADR-0017).
- Bulk operations use batched statements and run `ANALYZE` afterwards (R-4).
- Interactive `statement_timeout` is 5 s; jobs are 60 s per statement, with chunking.
