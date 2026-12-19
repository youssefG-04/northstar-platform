# Final technology decisions (Gate 4 proposal)

This is the summary of [TECHNOLOGY_STACK_EVALUATION.md](TECHNOLOGY_STACK_EVALUATION.md). Each line links to its ADR in [../adr/](../adr/).

**Status:** proposed for Gate 4 approval. **Versions are pinned at Gate 7**: the policy is the latest stable or LTS release supported by the managed services at project start.

## 1. The stack at a glance

| Layer | Decision | Purpose | ADR |
| --- | --- | --- | --- |
| Architecture style | **Modular monolith**: one codebase and one domain model, with separate deployables for the API, workers, scheduler and PDF/AI workers | Transactional integrity across 17 contexts with a small team; extractable later | 0002 |
| Backend | **Python + Django (LTS) + Django Ninja** | Productive, secure-by-default business-app framework; typed OpenAPI contract | 0003 |
| Frontend | **React + TypeScript SPA (Vite)**: TanStack Router and Query; Radix primitives with our design system; Tailwind with logical properties; FormatJS | Data-dense, authenticated UI with full RTL parity; staff app and client portal as separate bundles | 0004, 0020 |
| API | **REST + OpenAPI**: generated TypeScript client, cursor pagination, Problem Details errors, idempotency keys, signed webhooks | One contract for the web app, public API, MCP server and portal (narrowed) | 0019 |
| System of record | **PostgreSQL (managed)** | Row-level security, transactional DDL, numeric precision, full-text search | 0005 |
| Tenancy | **Shared schema + `organization_id` + composite foreign keys + row-level security**, with **regional cells** and a tenant directory | Isolation enforced in the database; residency through topology | 0006 |
| Jobs and events | **Celery on Amazon SQS**, transactional **outbox**, EventBridge Scheduler (or a single Celery Beat) | Reliable, idempotent async work; no lost side effects | 0007 |
| Cache and rate limits | **Valkey** (managed, Redis-compatible) | Rate limiting, short-lived caches and locks; never the system of record | 0008 |
| Files | **S3** with tenant prefixes, KMS, malware scanning and short-lived signed URLs | Secure document and media handling | 0009 |
| Search | **PostgreSQL full-text search** (Arabic and English) + `pg_trgm`; `pgvector` later if needed | Scoped search with no extra isolation surface | 0016 |
| Analytics | **Read models in PostgreSQL**, maintained by events, with nightly reconciliation | Fast, explainable dashboards | 0017 |
| Identity | **Django auth + django-allauth**: Argon2id, e-mail and password (no MFA, ADR-0058), invitations, reset; SSO through SAML/OIDC or WorkOS in R3 | Memberships stay in our domain; no per-user identity-provider cost for portal users | 0013 |
| Authorization | **In-process policy module** (`can`, `scope_filter`, `visible_fields`, `sod_check`) used by every endpoint, AI tool and export, plus row-level security for tenants | One enforcement point; tested as a matrix | 0014 |
| AI | **Provider abstraction**. Default **Anthropic Claude** (current family) via Bedrock or the Anthropic API; OpenAI and Gemini adapters. Tools are policy-checked services; writes are proposals | Governed AI; no model lock-in; per-tenant opt-in because of cross-border processing | 0015 |
| PDF | **HTML templates → WeasyPrint** (HarfBuzz Arabic shaping); headless Chromium as fallback | Bilingual invoices, proposals and reports | 0020 |
| Integrations | **Partner** for e-invoicing (Egypt ETA, Saudi ZATCA), ad-data connectors, e-signature and payments; **build** Xero, QuickBooks, Google and Microsoft integrations | Speed and compliance where specialists exist; control where mapping matters | 0018 |
| Cloud | **AWS**: ECS Fargate, RDS PostgreSQL, S3, SQS, ElastiCache (Valkey), KMS, Secrets Manager, CloudFront + WAF, SES | Broadest managed services in MENA; regional familiarity | 0010 |
| Cells | `mena-1` (UAE) first, **subject to the Egyptian legal opinion**; `ksa-1` when the AWS Saudi region is generally available; `eu-1` when needed; `eg-1` contingency (Huawei Cloud Cairo or a licensed local provider) | Data residency without code branches | 0006, 0010 |
| Infrastructure as code | **OpenTofu/Terraform** modules per cell | Reproducible, portable environments | 0010 |
| CI/CD | **GitHub Actions**, trunk-based, with required gates: types, tests per rule ID, architecture and isolation tests, contract drift, migration safety, security scans, N+1 budgets | Quality gates the brief requires | 0011 |
| Observability | **OpenTelemetry** + managed backend + Sentry; logs without personal data; security event log; SLOs | Operable without exposing customer data | 0012 |
| Mobile | **Responsive PWA** (no native apps before R4) | Time entry and approvals on phones | 0004 |
| Legacy | **New repository**; legacy frozen; rules ported as acceptance tests; read-only importer | Clean start without losing knowledge | 0022 |

## 2. Runtime view (per cell)

```mermaid
flowchart LR
  U[Staff browser / PWA] --> CDN[CloudFront + WAF]
  CU[Client portal user] --> CDN
  CDN --> SPA[Static SPA bundles]
  CDN --> API[API service - Django/Ninja on ECS Fargate]
  EXT[Public API / MCP clients] --> CDN
  API --> PG[(RDS PostgreSQL + row-level security)]
  API --> VK[(Valkey)]
  API --> S3[(S3 files, KMS)]
  API --> OUT[(Outbox table)]
  OUT --> RELAY[Outbox relay]
  RELAY --> SQS[[SQS queues]]
  SQS --> W[Workers: billing, e-invoice, sync, AI, PDF, export]
  SCH[EventBridge Scheduler] --> SQS
  W --> PG
  W --> S3
  W --> EINV[E-invoicing provider]
  W --> CONN[Ad-data connector partner]
  W --> ACC[Xero / QuickBooks]
  W --> LLM[AI provider: Bedrock / Anthropic / others]
  DIR[(Global tenant directory)] -.tenant to cell.-> CDN
```

## 3. Cost view (order of magnitude; to be validated with the provider calculator at Gate 7)

| Item | Driver | Note |
| --- | --- | --- |
| Per-cell baseline | Multi-AZ PostgreSQL, 2+ API tasks, 2+ worker tasks, Valkey, NAT, load balancer, CloudFront, WAF | Estimate **$1.5k–4k per month** per production cell at pilot scale. **Assumption, not quoted.** Staging is roughly 30–50% of production |
| Scales with tenants | Database size and IOPS, Fargate tasks, S3 storage and egress | Shared-schema tenancy keeps marginal cost per small tenant low |
| Scales with usage | AI tokens, connector accounts, e-invoice documents, email | **Pass-through costs**: metered against entitlements and priced into plans (FR-TEN-03, FR-AI-03) |
| Tooling | Observability, error tracking, CI minutes, security scanning | Mostly fixed monthly |
| Avoided costs | No Kubernetes platform team, no search cluster, no data warehouse, no per-user identity-provider fees | Revisit triggers are listed in the ADRs |

## 4. Risks and open items (must close before or during Gate 7)

| # | Item | Owner | Blocking? |
| --- | --- | --- | --- |
| 1 | **Egyptian legal opinion:** PDPC licensing for cross-border hosting (processor and controller roles) and for AI processing via cross-region inference; whether in-country hosting is needed | Founder / legal counsel | **Yes**, for pilots with real personal data (decides `mena-1` vs `eg-1`) |
| 2 | Saudi transfer assessment and the AWS Saudi region's general availability and service list | Legal / architecture | Before the first Saudi tenant (R2) |
| 3 | E-invoicing provider selection for Egypt ETA | Product / finance | Before the R1 billing slice |
| 4 | **Spike:** Django + row-level security + PgBouncer in transaction mode with `SET LOCAL`; performance and correctness | Engineering | Before R0 build |
| 5 | **Spike:** policy `scope_filter` with Django Ninja pagination; N+1 budgets | Engineering | Before R0 build |
| 6 | **Spike:** WeasyPrint bilingual invoice with mixed-direction lines, Arabic-Indic digits and embedded fonts | Engineering | Before the R1 billing slice |
| 7 | Connector partner shortlist (ad and analytics data) | Product | Before R2 |
| 8 | AI model selection per task with evaluation datasets; Bedrock cross-region inference terms | Engineering / legal | Before AI v1 ships (R1) |
| 9 | Hiring plan aligned with the stack (Python/Django, React/TypeScript, AWS) | Founder | Gate 7 |

## 5. Gate 4 decisions requested

1. Approve the stack in §1 and ADR-0001 to ADR-0022.
2. Approve **AWS** as primary cloud with the **cell model**. Acknowledge that the first production cell depends on the Egyptian legal opinion (§4, item 1).
3. Approve starting the three engineering spikes (§4, items 4–6) alongside Phase Five. They write no product code; they validate the architecture.
4. Commission the Egyptian legal opinion now. It is on the critical path to pilots.
