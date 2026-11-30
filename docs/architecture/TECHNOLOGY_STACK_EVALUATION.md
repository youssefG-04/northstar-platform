# Technology stack evaluation — Phase Four (Gate 4)

Inputs:

- The approved Gate 3 product definition ([../product/](../product/)), especially the non-functional requirements (NFR-*).
- The Gate 1 audit lessons ([../audit/TECHNICAL_DEBT_REPORT.md](../audit/TECHNICAL_DEBT_REPORT.md)).

The decisions are summarized in [FINAL_TECHNOLOGY_DECISIONS.md](FINAL_TECHNOLOGY_DECISIONS.md) and recorded in [../adr/](../adr/).

**Evidence:** regulatory and hosting facts were checked on 29 Nov 2026 (sources at the end). Framework characteristics are engineering knowledge as of mid-2026. **Exact versions are pinned at Gate 7.**

## 1. What the requirements demand from a stack

| Driver | Source | Implication |
| --- | --- | --- |
| A CRUD-heavy, rule-heavy business domain (17 contexts, ~90 functional requirements, financial correctness) | Domain model; L-, D-, E-, SOD- rules | Mature ORM and migrations, transactions, strong validation, high developer productivity |
| Strict tenant isolation, enforced in the data layer | NFR-SEC-01 | Database with row-level security; policies that scope every query |
| Arabic/English parity, RTL, Arabic plural rules, Arabic PDFs | NFR-I18N-01, FR-COM-03, FR-FIN-03 | i18n with ICU plurals; RTL-capable UI components; PDF rendering with Arabic shaping |
| AI tools that respect permissions, document intake, PDF parsing | FR-AI-*, FR-FIL-02 | Strong AI and document library ecosystem |
| Legacy domain logic and tests are Python | Gate 1 | Python lowers the risk of porting the rules (a factor, not the decider) |
| Data residency in MENA | NFR-SEC-05; §5 below | Deploy into specific regions or countries ("cells"); portability between clouds |
| Team scale: about 6–8 engineers, hiring in Egypt and the region | Roadmap | Mainstream, well-staffed technologies; avoid niche stacks |
| Fast time to value; no premature microservices | Brief §3.8 | Modular monolith first (ADR-0002) |

## 2. Backend

Weights (sum 100):

| Criterion | Weight |
| --- | --- |
| Domain fit and productivity | 20 |
| Security defaults | 15 |
| Maintainability | 15 |
| Ecosystem (finance, PDF, AI, i18n) | 15 |
| Hiring in Egypt and MENA | 10 |
| Performance and scalability | 10 |
| Integration capabilities | 5 |
| Long-term cost | 5 |
| Low complexity | 5 |

Scores are 1–5. Weighted score = Σ(score × weight) / 100.

| Option | Fit | Sec | Maint | Eco | Hire | Perf | Integ | Cost | Simpl | **Weighted** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **Python + Django** (+ typed API layer) | 5 | 5 | 4 | 5 | 4 | 3 | 4 | 4 | 4 | **4.40** |
| C# + ASP.NET Core | 3 | 5 | 5 | 3 | 3 | 5 | 4 | 3 | 3 | 3.85 |
| Python + FastAPI + SQLAlchemy | 4 | 3 | 4 | 4 | 3 | 4 | 4 | 4 | 3 | 3.70 |
| PHP + Laravel | 4 | 4 | 3 | 3 | 5 | 3 | 4 | 4 | 4 | 3.70 |
| TypeScript + NestJS | 3 | 4 | 4 | 3 | 4 | 4 | 4 | 4 | 3 | 3.60 |
| Go | 2 | 4 | 4 | 2 | 2 | 5 | 3 | 4 | 2 | 3.05 |

Rationale for the key scores:

- **Django:**
  - Batteries included: ORM, migrations, authentication and sessions, CSRF, admin (a ready platform-operator back office), and a mature i18n framework with Arabic locale support.
  - A long-term-support release cadence.
  - The strongest Python ecosystem for finance (`Decimal`), PDF, document parsing and AI SDKs.
  - Its main weakness is raw throughput and async ergonomics. Neither is a bottleneck for this workload: I/O-bound, a few hundred requests per second per cell. AI streaming can use ASGI views.
- **FastAPI:** excellent typed APIs and async. But authentication, admin, migrations conventions, permissions and project structure must be assembled and maintained by us. That is more security surface for a team building a finance and HR system.
- **NestJS:** one language across the stack is attractive. But every legacy rule must be rewritten in another language, and the finance, PDF-Arabic and document-AI ecosystems are thinner.
- **ASP.NET Core:** a technically excellent runtime with good security. Its regional hiring pool for product startups is smaller than Python's or PHP's, and its AI and document tooling is less central.
- **Laravel:** the strongest hiring pool in Egypt and a productive framework. It is weaker for AI and document processing, and the legacy rules would need porting to PHP.
- **Go:** too low-level for a CRUD-heavy, rule-heavy domain at this team size.

**Sensitivity:** if the team that is hired turns out to be predominantly TypeScript, NestJS rises to about 3.9 (Hire 5, Fit 4). Django still leads. The decision is robust unless hiring proves Python talent unavailable, which is unlikely in Cairo.

**Typed API layer on Django:**

| Option | Assessment |
| --- | --- |
| **Django Ninja** (Pydantic schemas, automatic OpenAPI) | **Chosen.** Typed request and response schemas; OpenAPI generates the frontend client |
| Django REST Framework | Most mature. Its serializer and permission conventions overlap with our own policy layer, and it is more verbose |
| GraphQL (Strawberry / Graphene) | Rejected for now. Harder to authorize per field and per record, cache and rate-limit; REST with OpenAPI meets the needs (ADR-0019) |

## 3. Frontend

Weights (sum 100):

| Criterion | Weight |
| --- | --- |
| Fit for an authenticated, data-dense app | 25 |
| Component ecosystem (tables, schedulers, charts) | 20 |
| Hiring | 15 |
| i18n and RTL | 15 |
| Low complexity | 15 |
| Performance | 10 |

| Option | Fit | Eco | Hire | i18n/RTL | Simpl | Perf | **Weighted** |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **React + TypeScript SPA (Vite)** | 5 | 5 | 5 | 4 | 4 | 4 | **4.60** |
| Next.js (React, server rendering) | 4 | 5 | 5 | 4 | 3 | 4 | 4.20 |
| Vue / Nuxt | 4 | 4 | 4 | 4 | 4 | 4 | 4.00 |
| Angular | 4 | 4 | 3 | 4 | 3 | 4 | 3.70 |
| SvelteKit | 4 | 3 | 2 | 3 | 4 | 5 | 3.45 |

Rationale:

- **No search-engine optimization is needed** for the app or the client portal. Both sit behind a login. Server rendering would add a Node runtime, a backend-for-frontend layer and a second place where authorization could go wrong.
- A static SPA served from a CDN calls one API, with one security boundary.
- **Next.js** stays an option for the public marketing site only, which is a separate project.
- **React** has the deepest ecosystem for:
  - data grids (TanStack Table with virtualization);
  - schedulers and Gantt charts;
  - accessible primitives with RTL direction support (Radix);
  - forms (React Hook Form with Zod).

Supporting choices (details in ADR-0004 and ADR-0020; the design system comes in Phase Six):

- **Routing and data:** TanStack Router (or React Router), TanStack Query, and an API client generated from OpenAPI.
- **UI:**
  - Accessible headless primitives (Radix) with our own design tokens.
  - Tailwind CSS using **logical properties**, such as `ms-*` and `me-*` instead of left and right, for RTL.
- **i18n:** FormatJS / ICU MessageFormat. Arabic needs six plural categories, which simple key–value i18n libraries handle poorly.
- **Charts:** Apache ECharts or visx. The choice is validated for RTL and Arabic labels in a Phase Six spike.

## 4. Data stores

| Need | Options considered | Choice | Why |
| --- | --- | --- | --- |
| System of record | **PostgreSQL**, MySQL, SQL Server, MongoDB, SQLite (legacy) | **PostgreSQL** (managed) | Row-level security for tenant isolation; transactional DDL (fixes legacy TD-18); `jsonb` for flexible attributes; exclusion and check constraints; `numeric`; mature managed offerings with point-in-time recovery. MySQL lacks row-level security. MongoDB is a poor fit for relational financial invariants. SQLite is single-writer (legacy TD-10) |
| Full-text search | **PostgreSQL FTS** (`arabic` and `english` configurations, plus `pg_trgm`), OpenSearch, Meilisearch | Postgres first | Enough for scoped search over CRM, projects and documents at our scale. A separate engine adds another tenant-isolation surface. Revisit at R3 |
| Cache, rate limits, locks | Redis, **Valkey**, Memcached | **Valkey** (Redis-compatible) via a managed service | Redis's 2024 licence change, and Valkey's BSD-licensed Linux Foundation fork, make Valkey the lower-risk default. It is protocol-compatible with Redis clients |
| Job broker | Redis/Valkey, **Amazon SQS**, RabbitMQ, PostgreSQL-based (Procrastinate) | **SQS** with Celery (ADR-0007) | Managed durability with no broker to operate. Procrastinate is the runner-up: transactional enqueue, smaller ecosystem |
| Files and media | **S3-compatible object storage**, database blobs, local disk (legacy) | **S3** with per-tenant prefixes, server-side encryption with KMS, signed URLs, malware scanning (ADR-0009) | Fixes legacy local-disk storage (TD-09) |
| Analytics | **Postgres read models**, ClickHouse, BigQuery, Snowflake | Postgres read models refreshed by events (ADR-0017) | Tenant-scoped, consistent with policies. Add a column store only when the measured data volume requires it |

## 5. Hosting, residency and infrastructure

### 5.1 Facts that constrain hosting (checked 29 Nov 2026)

| Fact | Consequence |
| --- | --- |
| **Egypt** has **no AWS, Azure, Google Cloud or Oracle cloud region**. Huawei Cloud has run a Cairo region since May 2024; AWS has only a CloudFront edge location in Cairo (secondary source) | No hyperscaler option inside Egypt today |
| **Egypt's data-protection law** (Law 151/2020): executive regulations issued 1 Nov 2025 (Decree 816/2025). A **licence or permit from the data-protection authority (PDPC) is required for transfers outside Egypt; cloud storage counts as a transfer.** The grace period ends around 31 Oct – 1 Nov 2026, so it is now effectively in force (law-firm sources) | Hosting Egyptian tenants' personal data abroad needs a **transfer licence**, or a lawful exception, confirmed by **Egyptian counsel**. This is a **gating legal workstream before pilots with real personal data** |
| **Saudi PDPL** transfer regulations (2024) and SDAIA's risk-assessment guideline (Feb 2025) permit transfers with safeguards and risk assessment. Some sector rules require in-Kingdom storage | Saudi tenants are best served from an in-Kingdom deployment |
| **AWS Saudi region** is targeted for **December 2026**; not yet listed as of Aug 2026. Microsoft's Saudi East region is targeted for late 2026. Google Cloud has had a Dammam region | In-Kingdom hosting becomes practical in time for R2 (Saudi launch) |
| **Amazon Bedrock** has been available in UAE (`me-central-1`) since Sep 2025. Claude models there run through **global cross-region inference**, so processing may occur outside the region | Every AI call is potentially a cross-border transfer. It needs disclosure, data minimization, tenant opt-in and legal basis (ADR-0015) |

### 5.2 Cloud provider

| Criterion | **AWS** | Google Cloud | Azure | Huawei Cloud | Local data centres in Egypt |
| --- | --- | --- | --- | --- | --- |
| MENA regions | UAE, Bahrain; Saudi (Dec 2026 target) | Dammam (Saudi), Doha | UAE; Saudi (late 2026 target) | Cairo, Riyadh (K) | Egypt only |
| Managed Postgres with point-in-time recovery, object storage, KMS, queues, containers | Complete | Complete | Complete | Partial (K) | Varies; usually VMs only |
| AI access to the chosen models | Bedrock (Claude) | Vertex AI (Claude, Gemini) | Azure AI (OpenAI; Claude available in Foundry, K) | Limited (K) | Through external APIs |
| Hiring familiarity in Egypt | Highest (K) | Medium | Medium–High | Low | — |
| **Fit** | **Primary** | Strong alternative (Saudi now) | Viable | Candidate for an **Egypt-resident cell** if the law requires it | Candidate for the same cell |

**Choice:** AWS as the primary cloud. The architecture must stay portable:

- containers;
- PostgreSQL;
- S3-compatible APIs;
- OpenTelemetry;
- Terraform/OpenTofu.

That way a **regional cell** can run on another provider (Huawei Cloud Cairo or a local provider) if Egyptian counsel or customers require in-country hosting.

### 5.3 Compute and runtime

| Option | Assessment |
| --- | --- |
| **ECS on Fargate** (containers, no servers to manage) | **Chosen.** Low operational load for a small team; autoscaling; works with private networking |
| Kubernetes (EKS) | Powerful but needs dedicated platform engineering. Revisit if cell count or workload types grow |
| App Runner, Elastic Beanstalk | Too constrained for workers, private networking and multiple services |
| Plain virtual machines | Manual patching and scaling. Allowed only for an Egypt-resident cell where no managed container service exists |

### 5.4 Delivery and operations

| Area | Choice | Alternatives considered |
| --- | --- | --- |
| Source control and CI/CD | GitHub + GitHub Actions; trunk-based development; required checks | GitLab CI (equally viable), CircleCI |
| Infrastructure as code | OpenTofu (or Terraform), with modules per cell | CDK, Pulumi |
| Containers | Docker images, minimal base, signed; image scanning in CI | — |
| Observability | OpenTelemetry for traces, metrics and logs → a managed backend; Sentry for errors; logs free of personal data | Self-hosted Grafana stack (operational load) |
| Secrets | AWS Secrets Manager and KMS; no secrets in images or the repository | Vault (operational load) |
| Email | Amazon SES, plus a transactional provider as fallback | Postmark, SendGrid |
| Edge | CloudFront and AWS WAF; TLS everywhere | Cloudflare |
| Backups | Managed point-in-time recovery, plus daily snapshots copied cross-region **within the allowed jurisdiction**, plus object-storage versioning. Quarterly restore drills | — |

## 6. Cross-cutting libraries and services

| Concern | Choice | Notes |
| --- | --- | --- |
| Identity (login, MFA, invitations, SSO later) | Django authentication + **django-allauth** (MFA with authenticator apps and WebAuthn; OIDC and SAML providers) | External identity providers (Auth0, Cognito, Keycloak, WorkOS) were compared in ADR-0013. Keeping identity in our database simplifies tenancy memberships. WorkOS remains an option for enterprise SSO (R3) |
| Authorization | In-process **policy module** that produces query filters plus object checks, backed by PostgreSQL row-level security | OpenFGA and Cedar were compared in ADR-0014 |
| Background jobs | Celery with SQS; Celery Beat or EventBridge Scheduler; transactional **outbox** for domain events | ADR-0007 |
| PDF | HTML templates → **WeasyPrint** (Pango/HarfBuzz shaping with RTL). A spike is required with Arabic invoice samples; fall back to headless Chromium if it fails | The legacy reportlab pipeline is reference material only |
| Money | `Decimal` + integer minor units + ISO 4217 currency; foreign-exchange rate snapshots | ADR-0021 |
| AI | Provider abstraction. Default **Anthropic Claude** (current family) via Amazon Bedrock or the Anthropic API; OpenAI and Gemini adapters retained | ADR-0015; the model is chosen per task by evaluation datasets (NFR-AI-01) |
| E-invoicing | Accredited providers per country (Egypt ETA; Saudi ZATCA). No direct certification in R1 | ADR-0018 |
| Ad-data connectors | Partner or ETL provider; we own the joined model | ADR-0018 |
| Accounting sync | Direct Xero and QuickBooks integrations first. Unified accounting APIs were evaluated in ADR-0018 | — |

## 7. Rejected approaches (and why)

| Approach | Why rejected |
| --- | --- |
| Microservices from day one | 17 contexts maintained by about 8 engineers would multiply deployment, consistency and isolation risk. A modular monolith with enforced boundaries can be split later (ADR-0002) |
| Evolving the legacy stack (standard-library server, SQLite) | Gate 1 TD-01, 03, 09 and 10: no tenancy, single writer, no production server |
| Odoo or another ERP as the runtime | Contradicts the brief (an independent product) and the agency-native user-experience strategy |
| GraphQL as the primary API | Authorization and caching complexity; REST with OpenAPI is enough |
| Server rendering for the app | No search-engine need; adds runtime and security surface |
| Database-per-tenant as the default | Operational cost at thousands of small tenants. Kept as an option for enterprise or residency cells (ADR-0006) |

## Sources (hosting and regulation)

- Saudi cloud regions:
  - [AWS Saudi region announcement](https://press.aboutamazon.com/2024/3/aws-to-launch-an-infrastructure-region-in-the-kingdom-of-saudi-arabia)
  - [Channel Insider: AWS December target for Saudi](https://www.channelinsider.com/infrastructure/news-aws-cloud-region-launch-emea-saudi-arabia/)
  - [Microsoft Saudi Arabia East region (CairoScene)](https://cairoscene.com/Buzz/Microsoft-Saudi-Arabia-East-Datacentre-Region-to-Go-Live-in-Late-2026)
- Egypt cloud market: [Egypt cloud providers 2026 (vendor guide)](https://momentumx.cloud/egypt-cloud-providers-2026/)
- Egypt data protection:
  - [CMS: Egypt PDPL executive regulations](https://cms.law/en/are/legal-updates/egypt-s-pdpl-executive-regulations-issued-one-year-compliance-countdown-begins)
  - [Clyde & Co: Egypt data privacy update](https://www.clydeco.com/en/insights/2026/01/egypt-regulatory-update-on-data-privacy)
  - [Kennedys: Egypt PDPL countdown](https://www.kennedyslaw.com/en/thought-leadership/article/2026/egypt-s-personal-data-protection-law-the-compliance-countdown-has-begun)
- Saudi data protection:
  - [King & Spalding: Saudi transfers](https://www.kslaw.com/news-and-insights/international-personal-data-transfers-under-saudi-arabias-data-protection-law)
  - [Clyde & Co: Saudi risk assessment guideline](https://www.clydeco.com/en/insights/2025/03/update-on-saudi-arabia-risk-assessment-guidelines)
- AI in the Middle East:
  - [AWS: Bedrock in UAE](https://aws.amazon.com/about-aws/whats-new/2025/09/amazon-bedrock-middle-east-uae-region)
  - [AWS: Claude cross-region inference in the Middle East](https://aws.amazon.com/blogs/machine-learning/introducing-amazon-bedrock-global-cross-region-inference-for-anthropics-claude-models-in-the-middle-east-regions)
