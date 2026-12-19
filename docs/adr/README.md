# Architecture decision records

| ADR | Title | Status |
| --- | --- | --- |
| [0001](ADR-0001-record-architecture-decisions.md) | Record architecture decisions | Accepted (proposal) |
| [0002](ADR-0002-modular-monolith.md) | Modular monolith first | Accepted (proposal) |
| [0003](ADR-0003-backend-python-django.md) | Backend: Python + Django + Django Ninja | Accepted (proposal) |
| [0004](ADR-0004-frontend-react-spa.md) | Frontend: React + TypeScript SPA | Accepted (proposal) |
| [0005](ADR-0005-postgresql-system-of-record.md) | PostgreSQL as the system of record | Accepted (proposal) |
| [0006](ADR-0006-multi-tenancy-strategy.md) | Multi-tenancy: shared schema + row-level security + cells | Accepted (proposal) |
| [0007](ADR-0007-background-jobs-and-events.md) | Jobs (Celery + SQS), outbox, scheduling | Accepted (proposal) |
| [0008](ADR-0008-cache-and-rate-limiting.md) | Valkey for cache and rate limits | Accepted (proposal) |
| [0009](ADR-0009-file-storage.md) | S3 file storage with scanning and signed URLs | Accepted (proposal) |
| [0010](ADR-0010-cloud-hosting-and-cells.md) | AWS with regional cells | Accepted (proposal), legal dependency |
| [0011](ADR-0011-ci-cd-and-quality-gates.md) | CI/CD and quality gates | Accepted (proposal) |
| [0012](ADR-0012-observability.md) | Observability | Accepted (proposal) |
| [0013](ADR-0013-identity-and-authentication.md) | Identity: Django + allauth; SSO in R3 (MFA removed by 0058) | Accepted (proposal) |
| [0014](ADR-0014-authorization-policy-layer.md) | Authorization policy layer | Accepted (proposal) |
| [0015](ADR-0015-ai-integration.md) | AI integration | Accepted (proposal) |
| [0016](ADR-0016-search.md) | PostgreSQL full-text search first | Accepted (proposal) |
| [0017](ADR-0017-analytics-and-read-models.md) | Analytics read models | Accepted (proposal) |
| [0018](ADR-0018-integrations-buy-vs-build.md) | Integrations: buy or partner vs build | Accepted (proposal), vendors pending |
| [0019](ADR-0019-api-style.md) | REST + OpenAPI | Accepted (proposal) |
| [0020](ADR-0020-internationalization.md) | Arabic/English and RTL | Accepted (proposal) |
| [0021](ADR-0021-money-time-and-numbers.md) | Money, time and numbers | Accepted (proposal) |
| [0022](ADR-0022-legacy-codebase-disposition.md) | Legacy codebase disposition | Accepted (proposal) |
| [0023](ADR-0023-connection-pooling-and-rls.md) | Connection pooling: PgBouncer (transaction mode) + Django pool, with RLS | Accepted |
| [0024](ADR-0024-ui-fonts.md) | UI fonts: Noto Sans Arabic + Noto Sans | Accepted |
| [0025](ADR-0025-charts.md) | Charts: visx + design-system components, adaptive RTL | Accepted |
| [0026](ADR-0026-scheduler-and-gantt.md) | Scheduler, Gantt and calendar views (hybrid, free only); Gantt built (SVAR failed RTL); implemented in S1.5b with FullCalendar 7 for calendars | Accepted |
| [0027](ADR-0027-design-token-pipeline.md) | Design tokens with Style Dictionary; palette checker kept | Accepted |
| [0028](ADR-0028-local-service-stand-ins.md) | Local and CI stand-ins: SeaweedFS (S3), ElasticMQ (SQS), ClamAV, Mailpit (SES) | Accepted |
| [0029](ADR-0029-sales-hierarchy-and-hierarchical-scopes.md) | Sales hierarchy: organizational units, hierarchical scopes (T, D), separate reassign and export permissions | Accepted |
| [0030](ADR-0030-pdf-rendering.md) | PDF rendering: WeasyPrint in the kernel, bundled Noto fonts, R-6 template rules | Accepted |
| [0031](ADR-0031-field-level-encryption.md) | Field-level encryption of national ID and passport numbers: AES-GCM key ring outside the database, row-bound ciphertexts, blind index for duplicates | Accepted |
| [0032](ADR-0032-approvals-engine.md) | One approvals engine for every context: versioned rule-based chains, version-bound decisions, SOD-1 with a database backstop, one inbox | Accepted |
| [0033](ADR-0033-delivery-context.md) | The delivery context: scope P owned by delivery and registered by model label (one owner per scope), quality and review approvals on the engine, project administration as a relation, staffing list | Accepted |
| [0034](ADR-0034-resourcing-and-time.md) | The resourcing context: time entries on tasks for their assignee (D-8, 24 h a day under a row lock), weekly timesheets locked on approval (N-3), approval by `time:approve` scope on the engine, rate snapshot | Accepted |
| [0035](ADR-0035-bookings-and-schedule.md) | Bookings by person or role and week: confirmed and tentative work never added together (N-11), capacity net of leave (N-12), who may book whom, what frees planned weeks |
| [0036](ADR-0036-invoicing.md) | Invoice runs and invoices: sources marked once billed, what each kind of work bills and when, frozen once issued (L-13), gap-free numbers (N-5), kept exchange rates (N-7), a second person for large invoices (SOD-5) |
| [0037](ADR-0037-payments-and-credit-notes.md) | Payments and credit notes: what is owed is calculated, never above an invoice's balance (L-14, N-9), and a credited invoice can be billed again |
| [0038](ADR-0038-expenses.md) | Expenses: own context, approved by someone else with the receipt (SOD-1), billed to the client once at the amount spent (N-10) |
| [0039](ADR-0039-e-invoicing.md) | Egyptian e-invoicing: our document, a provider's signature, or registration by hand; rejected is never final (N-8) |
| [0040](ADR-0040-client-portal.md) | Client portal: its own site and allowlisted API, one client company per user, only what was sent, decisions bound to a version (SOD-8, N-4, N-19) |
| [0041](ADR-0041-analytics-read-models.md) | Analytics read models: rebuilt whole per tenant on events, nightly and on first read; every figure known or unavailable with reasons; fees never shared out (L-15, L-16, N-17) |
| [0042](ADR-0042-deployment-and-infrastructure.md) | Deployment and infrastructure: OpenTofu per account, one backend image on ECS Fargate, apps on S3 + CloudFront at the same origin, OIDC pipeline that promotes one image from staging to an approved production |
| [0043](ADR-0043-local-first.md) | Local only, for now: every service in Docker on the Mac, production infrastructure code kept but not activated, one list of external paid services with free local alternatives |

"Accepted (proposal)" becomes "Accepted" once Gate 4 is approved.
| [0044](ADR-0044-role-homes.md) | Role homes: one page per role at `/`, homes offered by permission, every figure the figure of its report (restricted or unavailable with reasons, never zero), whole-month periods; a fixed "now" header for browser tests in development only |
| [0045](ADR-0045-ai-assistant.md) | The AI assistant, v1: one provider interface (local Ollama model by default, Claude when a key is set, a rehearsal stand-in for tests), off until the Owner accepts the disclosure, read tools run as the person asking, answers whose numbers are traced to their sources and whose arithmetic is done by code, a monthly cap, metering without content, 12-month retention |
| [0046](ADR-0046-built-in-automations.md) | Built-in automations: six daily rules (deadline risk, timesheet reminders, budget and retainer thresholds, overdue invoices, renewal reminders, stale deals) that only notify the person who can act, once per subject and period (UUIDv5 event ids), each a separate daily job, each switchable in settings |
| [0047](ADR-0047-subscription-and-entitlements.md) | Subscription and entitlements: one pilot plan set by hand (AI, portal, 25 seats, 50 GB), narrowed per organization by the operator; features and limits enforced at the API through a kernel interface the subscription context answers; `/me` lists the plan's features |
| [0048](ADR-0048-organization-export.md) | The organization's export: the Owner asks with step-up; a worker writes every tenant table as JSON Lines, binary values, people and every clean file into one zip with a checksummed manifest; secrets and identity numbers left out; kept 7 days, downloaded through a link valid for minutes; every step audited |
| [0049](ADR-0049-break-glass-support-access.md) | Break-glass support access: operators marked by hand ask one organization with a reason for at most 72 hours; an Owner approves with step-up; the operator holds a read-only support membership (no seat, no role, no sensitive class), writes refused at the session, every read that returns data in the tenant's audit log and listed in Administration; revocable at any time and closed at its end |
| [0050](ADR-0050-onboarding-wizard-and-template-packs.md) | The onboarding wizard and template packs: five steps (legal entity, pack, import, invites, integrations), three found done from records, finished once every step is done or skipped; three packs from the legacy catalogue copied once through each context's use cases, reusing records by name, with no prices or KPIs; for settings managers; an activation checklist read from records |
| [0051](ADR-0051-legacy-importer.md) | The legacy importer: an operator's command that reads only an untouched, 25/25-validated, signed-off interchange into a new organization in one transaction; records loaded with their history through each context's legacy loader, keeping the interchange's ids; the rest kept aside (restricted records encrypted) with every legacy id; reconciled again after loading, any difference rolls back; no legacy passwords, no address taken as verified; CRM and commercial records through their own field rules, refused values cleared and listed, billing schedules kept aside until invoices; delivery and time as they were, with work waiting for a review one step back and project budgets and campaign results kept aside; legacy invoices as frozen history, payments with their allocations, billing schedules settled against imported invoices, project costs kept aside; a final reconciliation report |
| [0052](ADR-0052-pilot-security-controls.md) | Pilot security controls: one content security policy enforced at the edge and in the preview builds (no inline scripts or styles, Trusted Types), libraries adapted at build time; API rate limits per person and per organization, open when Valkey is down; statement timeouts (5 s requests, 60 s jobs) answered `busy`; scrubbed logs; an audit coverage test over the whole suite; cache keys naming their organization; AI spend alerts at 80% and 100% of the cap |
| [0053](ADR-0053-security-scans.md) | Security scans: pinned scanners in containers; `make iac-scan` in every gate (OpenTofu format, Trivy configuration, actionlint, hadolint, pinned actions), accepted findings listed with reasons; the tasks' outbound rule narrowed; `make image-scan` and `make dast` (ZAP baseline, signed in, both apps and the API contract) as release checks |
| [0054](ADR-0054-performance-testing.md) | Performance testing on the local stack: k6 in a container; one large agency built the same way every time, its history inserted in bulk and marked billed; the API run as a cell runs it; load users signed in through the real API within its limits, each opening only what their navigation shows; the results are this machine's baseline for G-REL-4 |
| [0055](ADR-0055-fairness-limits.md) | Fairness limits between organizations: at most three questions to the assistant answered at once per organization (`ai.busy`); at most 4 requests served at once per organization across the cell and 8 waiting up to 2 s, in turn, counted in Valkey, open when it is down, off in development; at most one export an hour; the limits a minute kept; every background task imported while Django starts |
| [0056](ADR-0056-local-restore-drill.md) | The restore drill on this Mac: `make restore-drill` backs up a database and the files it needs, restores beside the original (never over it), and compares rows, schema, row-level security and grants, checks isolation as the app role and the files' checksums, and records the recovery time; on the Mac the recovery point is the last backup |
| [0057](ADR-0057-working-through-an-outage.md) | Working through a service outage: the cache never takes a request down (a miss when Valkey is down, its limits open); a job a change asks for is sent after the change is saved and kept in the outbox when the queue is down; e-mail is sent at once then; `make game-day` each quarter, its findings in RUNBOOKS |
| [0058](ADR-0058-sign-in-without-two-factor.md) | Sign-in with e-mail and password only: no second factor, passkeys or recovery codes for anyone (the product owner's decision, 19 Dec 2026, risk accepted); step-up, sign-in limits, breached-password check and shorter privileged idle sessions kept |
