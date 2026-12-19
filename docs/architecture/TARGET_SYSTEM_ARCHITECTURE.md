# Target system architecture — Phase Five (Gate 5)

This document is the overall view. Details are in:

- [BACKEND_ARCHITECTURE.md](BACKEND_ARCHITECTURE.md)
- [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md)
- [DATABASE_ARCHITECTURE.md](DATABASE_ARCHITECTURE.md)
- [MULTI_TENANCY_DESIGN.md](MULTI_TENANCY_DESIGN.md)
- [API_SPECIFICATION.md](API_SPECIFICATION.md)
- [SECURITY_ARCHITECTURE.md](SECURITY_ARCHITECTURE.md)
- [SYSTEM_DIAGRAMS/](SYSTEM_DIAGRAMS/)

The decisions are in [../adr/](../adr/). The evidence is in [SPIKE_RESULTS.md](SPIKE_RESULTS.md).

## 1. Architectural drivers → tactics

| Quality attribute (NFR) | Tactics |
| --- | --- |
| Tenant isolation (SEC-01) | Tenant context per transaction. Row-level security that fails closed. Composite foreign keys. A policy layer on every read and write. Isolation test suite. Cells for residency (spike rules R-1…R-4) |
| Correctness of money and approvals (DATA-01, SOD-*) | Explicit state machines with command endpoints. Immutable financial documents with new-version or credit-note corrections. Database constraints. Idempotency keys. Transactional outbox |
| Performance (PERF-01…04) | SQL-level scoping. Keyset pagination. Query budgets in CI. Read models for dashboards. Separate worker pools for heavy jobs. CDN for static assets |
| Availability and recovery (REL-01) | Multi-availability-zone database with point-in-time recovery. Stateless API and worker tasks. Queue retries and dead-letter queues. Restore drills. Each cell is an independent failure domain |
| Security (SEC-02…05) | E-mail and password sign-in (no MFA, ADR-0058). Least privilege. Sensitive-data classes. Encryption at rest and in transit. Secrets vault. Strict CSP. Malware scanning. Audit and security event logs |
| Localization (I18N-01) | ICU messages. Logical CSS. Bilingual content fields. Arabic PDF pipeline (spike 3) |
| Maintainability (MAINT-01) | Modular monolith with enforced boundaries. Typed contracts (OpenAPI → TypeScript). Rule-ID tests. ADR discipline |
| AI governance (AI-01) | Tools only through application services and the policy layer. Proposals that a human confirms. Metering, caps and evaluation datasets. Per-tenant opt-in |

## 2. System context

```mermaid
flowchart TB
  staff["Agency staff<br/>browser / PWA"] --> NS
  client["Client users<br/>portal"] --> NS
  ext["Customer systems<br/>public API / MCP / webhooks"] <--> NS
  op["Platform operators<br/>vendor back office"] --> NS
  NS["Northstar platform<br/>(one cell per jurisdiction)"]
  NS <--> einv["E-invoicing providers<br/>Egypt ETA / Saudi ZATCA"]
  NS <--> ads["Ad/analytics connector partner<br/>Meta, Google, TikTok..."]
  NS <--> acc["Accounting<br/>Xero, QuickBooks"]
  NS <--> gw["Google Workspace / Microsoft 365<br/>calendar, email"]
  NS <--> ai["AI providers<br/>Claude via Bedrock/Anthropic, others"]
  NS --> mail["Email delivery"]
  NS <--> pay["Payment and e-signature providers"]
```

## 3. Logical architecture (one codebase)

```
┌──────────────────────────── Clients ─────────────────────────────┐
│ Staff SPA │ Portal SPA │ Public API / MCP │ Operator back office │
└───────────────────────────────┬──────────────────────────────────┘
                  API layer (Django Ninja routers, OpenAPI)
                  ─ auth · tenant context · rate limit · idempotency · i18n ─
┌───────────────────────────────┴──────────────────────────────────┐
│ Application services (commands / queries) per bounded context    │
│ Tenancy · IAM · People · CRM · Commercial · Delivery · Resourcing│
│ & Time · Finance · Client Results · Portal · Files · Approvals · │
│ Notifications · Automation & AI · Integrations · Analytics · Audit│
│        ↑ every call → Policy module (can / scope_filter /        │
│          visible_fields / sod_check)                             │
├──────────────────────────────────────────────────────────────────┤
│ Domain layer: entities, value objects, state machines, invariants│
├──────────────────────────────────────────────────────────────────┤
│ Infrastructure: ORM repositories (tenant-scoped), outbox, queues,│
│ storage, provider adapters (e-invoice, connectors, AI, email…)   │
└───────────────────────────────┬──────────────────────────────────┘
      PostgreSQL (row-level security) · S3 · SQS · Valkey · KMS
```

Rules:

- **Dependencies point downward.** API → application → domain ← infrastructure, with the domain depending on interfaces only.
- **Modules communicate only** through the public application-service API of the other module, or through domain events (ADR-0002). An architecture test enforces this.
- **AI tools, the MCP server, imports and automations are clients of the application services**, exactly like the API. There is no side door to the database.

## 4. Deployment architecture

- **Global (vendor) layer:**
  - The tenant directory, which maps a tenant to its cell; holds plan and status; contains no business data.
  - Sign-up and onboarding routing.
  - The vendor's subscription billing.
  - The status page.
- **Cells:** one per jurisdiction (`mena-1`, `ksa-1`, `eu-1`; `eg-1` as a contingency). Each is a complete, independent deployment:
  - CloudFront with WAF;
  - an ECS Fargate API service, worker services per queue class, the outbox relay and the scheduler;
  - RDS PostgreSQL (Multi-AZ, point-in-time recovery);
  - S3, SQS, ElastiCache Valkey, KMS and Secrets Manager.
- **Static SPAs** are built once, served from the CDN, and configured at runtime with the cell's API origin. The origin is resolved through the directory at login.
- **Environments** per cell: dev, staging and prod. Lower environments never contain production data.

The diagrams are in [SYSTEM_DIAGRAMS/04-deployment-cell.md](SYSTEM_DIAGRAMS/04-deployment-cell.md).

## 5. Key runtime flows

1. **Authenticated request (read):**
   1. The session cookie is validated and the membership resolved.
   2. A transaction begins and `set_config('app.org_id', …, true)` is called.
   3. The policy `scope_filter` is applied to the query.
   4. The response schema masks fields by sensitive class (`visible_fields`).
   5. The transaction commits, which clears the tenant context (spike S1.5).
2. **Command (write):**
   1. The same prelude as a read, plus `can()` and `sod_check()`.
   2. Invariants are checked in the domain layer and by database constraints.
   3. The state change and the **outbox events** are written in one transaction.
   4. The audit event is written in the same transaction.
   5. After commit, the relay publishes to SQS, and consumers update read models, send notifications, call integrations and fire webhooks.
3. **Issue invoice with e-invoicing:**
   1. The issue command allocates a gap-free number, snapshots tax and FX, and locks the invoice (`issued`).
   2. An `InvoiceIssued` event leads to an e-invoice job: provider submission (idempotent), polling or callback, then `EInvoiceAccepted` or `Rejected`.
   3. A rejection opens a correction task. The invoice cannot be finalized until it is resolved.
4. **AI proposal:**
   1. The user asks.
   2. The model calls read tools, which are application queries run as that user.
   3. The model proposes a command.
   4. The system dry-runs it in a rolled-back savepoint and shows a validation result.
   5. The user confirms.
   6. The command is executed as that user, with an audit and tool-call log.
5. **Metric sync:**
   1. The scheduler triggers per connection.
   2. The connector partner API is called.
   3. Daily facts are upserted.
   4. A `MetricsSynced` event updates the results read models.

Sequence diagrams are in [SYSTEM_DIAGRAMS/](SYSTEM_DIAGRAMS/).

## 6. Cross-cutting concerns (where they live)

| Concern | Owner | Mechanism |
| --- | --- | --- |
| Tenant context | Platform middleware and worker base task | Transaction-local setting; fails closed |
| Authorization | Policy module | `can`, `scope_filter`, `visible_fields`, `sod_check` |
| Validation | API schemas (shape), domain (invariants), database (constraints) | Three layers, each necessary |
| Transactions | Application service boundary | One command = one transaction (+ outbox) |
| Idempotency | API (header) and jobs (key) | `idempotency_keys` table with stored result |
| Audit | Application services | `audit_events` written in the same transaction |
| Events | Outbox | At-least-once delivery; consumers deduplicate |
| Localization | API (Accept-Language), templates, SPA | ICU / gettext; bilingual fields |
| Feature flags and entitlements | Tenancy module | Checked in application services, not only in the UI |
| Observability | Platform | OpenTelemetry spans per request, job and integration call; tenant ID as an attribute |

## 7. Scaling path (what changes, and when)

| Trigger | Change |
| --- | --- |
| API p95 rises with load | Scale out API tasks; read replica for heavy read models |
| A job class starves others | Dedicated queue and worker service (already separated by class) |
| Dashboards miss targets on large tenants | More read models; partition large fact tables by month; column store (ADR-0017 revisit) |
| A cell exceeds database capacity | Vertical scaling, then a **new cell** (tenants move by export and import; UUIDs avoid collisions) |
| Enterprise isolation demand | Dedicated database or cell for that tenant (same code) |
| A module needs independent scaling or release | Extract along the existing module boundary (ADR-0002 revisit) |

## 8. Failure modes and responses

| Failure | Effect | Response |
| --- | --- | --- |
| E-invoicing provider down | Invoices stay "issued, pending submission" | Retry with backoff, alert Finance; invoices cannot be marked final; the provider abstraction allows failover |
| Connector partner outage | Results stale | Show "last synced" with a staleness warning; no fabricated values (L-15 spirit) |
| AI provider down or over cap | AI features unavailable | Explicit unavailable state; core workflows are unaffected (legacy principle: no simulated answers) |
| Database failover | Seconds of write errors | Idempotent retries from clients and jobs |
| Outbox relay lag | Notifications and read models delayed | Lag alert; read models reconcile nightly |
| Region outage | Cell down | Restore from cross-region backups **within the jurisdiction** where the law allows; documented RTO ≤ 4 h |
