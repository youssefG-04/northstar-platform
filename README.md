# Northstar platform

The agency operating system for digital, creative and marketing agencies: sell → deliver → bill → measure margin → prove results. It is bilingual (Arabic/English, RTL) and multi-tenant SaaS.

This repository is the **new platform** (ADR-0022). The legacy Northstar application (HR-PLatform) is frozen and serves only as the specification and migration source.

| Area | Where |
| --- | --- |
| Product, architecture, UX, security, AI, migration and quality specifications | [docs/](docs/README.md) |
| Architecture decisions | [docs/adr/](docs/adr/README.md) |
| Business-rule catalogue (acceptance tests) | [docs/quality/business_rules.yaml](docs/quality/business_rules.yaml) |
| Implementation roadmap and slice reports | [docs/delivery/](docs/delivery/) |
| Backend (Python 3.13, Django 5.2 LTS, Django Ninja, PostgreSQL 17) | [backend/](backend/) |
| Frontend (React 19, TypeScript 6.0, Vite 8, pnpm workspace) | [frontend/](frontend/) |
| Local infrastructure (Docker) | [infra/](infra/) |
| Custom security rules (Semgrep) | [tools/semgrep/](tools/semgrep/) |

## Quick start (local)

Requirements: Docker, [uv](https://docs.astral.sh/uv/) 0.13+, Node.js 22.12+ (CI uses 24) with corepack. PDF rendering (ADR-0030) needs Pango: `brew install pango` on macOS, `apt-get install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0` on Debian or Ubuntu.

```bash
cp .env.example .env               # local-only values; never commit .env
make up                            # PostgreSQL 17, PgBouncer, Valkey, S3 (SeaweedFS), SQS (ElasticMQ), ClamAV, Mailpit (ADR-0028)
make backend-install frontend-install

# API (development settings; migrations run as the owner role)
cd backend
export DJANGO_SETTINGS_MODULE=northstar.settings.dev
uv run python manage.py migrate --database owner
uv run python manage.py dev_bucket                 # creates the local S3 bucket once
uv run python manage.py runserver 127.0.0.1:8001   # http://127.0.0.1:8001/api/v1/docs

# Staff app, in another terminal: Vite forwards /api and /_allauth to the API (same origin, so cookies and CSRF work)
cd frontend && corepack pnpm --filter @northstar/staff dev   # http://localhost:5173

# Background work, each in its own terminal (from the repository root)
make worker                        # Celery worker: e-mail, file scans, event handlers
make relay                         # outbox relay: committed domain events -> queue
```

Sign up at `/account/signup`. E-mail is sent by the worker to **Mailpit**, a local mail catcher: open
http://127.0.0.1:8025, follow the confirmation link, sign in, then create your organization. Owners must turn on two-factor authentication (any authenticator app) before continuing.

```bash
make ci                            # every quality gate, as CI runs them (includes the e2e suite)
make e2e                           # Playwright only: fresh northstar_e2e database, axe + visual checks
```

## Quality gates

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) and `make ci` enforce the gates in [docs/quality/QUALITY_GATES.md](docs/quality/QUALITY_GATES.md):

- formatting and lint;
- strict types;
- tests;
- dependency audits;
- custom Semgrep rules and their self-tests;
- secret scanning;
- business-rule catalogue validation and rule-ID coverage;
- tenant isolation and policy-matrix suites generated for every route and role;
- design-system checks (tokens, contrast, chart palette, logical CSS), translations, bundle budget;
- the generated API client matches the backend contract;
- end-to-end tests with axe in English/Arabic × light/dark × desktop/mobile, and visual baselines.

A feature is done only when it meets the Definition of Done ([ACCEPTANCE_CRITERIA §1](docs/quality/ACCEPTANCE_CRITERIA.md)).

## Status

**Completed slices:** S0.1 repository and CI ([report](docs/delivery/slices/S0.1.md)); S0.3 tenancy kernel ([report](docs/delivery/slices/S0.3.md)); S0.4 identity and policy ([report](docs/delivery/slices/S0.4.md)); S0.5 frontend foundation ([report](docs/delivery/slices/S0.5.md)); S0.6 decisions and spikes ([report](docs/delivery/slices/S0.6.md), [research](docs/delivery/slices/S0.6_RESEARCH.md)); S0.7 files and notifications ([report](docs/delivery/slices/S0.7.md)); S0.8 proof slice, clients and contacts ([report](docs/delivery/slices/S0.8.md)). Sales hierarchy and permissions: Sales Director → Managers → Team Leaders → Representatives ([report](docs/delivery/slices/SALES_HIERARCHY.md), [research](docs/research/SALES_HIERARCHY_RESEARCH.md), ADR-0029). S1.3 CRM: leads, opportunities and the pipeline board, activities, custom fields, targets ([report](docs/delivery/slices/S1.3.md)). S1.4 Commercial: catalogue and rate cards, proposals with PDFs and a client decision link, agreements and change orders ([report](docs/delivery/slices/S1.4.md), ADR-0030). S1.1 People: the organization structure for every function, employee profiles with masked and encrypted personal data, pay history, positions and skills, the working calendar ([report](docs/delivery/slices/S1.1.md), ADR-0031). S1.2 Leave and approvals: one approvals engine and inbox for leave, discounts, agreements and change orders; leave types, balance ledger, requests and cancellation; capacity minus approved leave; holidays per legal entity ([report](docs/delivery/slices/S1.2.md), ADR-0032). S1.5a Delivery: projects from templates, tasks on a list and a board with quality approval, dependencies, deliverables with briefs, versions and internal review, milestones, risks, budgets, closing, campaigns ([report](docs/delivery/slices/S1.5a.md), ADR-0033). S1.5b Delivery: the interactive timeline (Gantt) with keyboard and drag rescheduling, and the calendar of deadlines, milestones, campaigns and leave ([report](docs/delivery/slices/S1.5b.md), ADR-0026). S1.6a Time: time entry on tasks with a timer, weekly timesheets with approval, lock and audited reopening ([report](docs/delivery/slices/S1.6a.md), ADR-0034). S1.6b Schedule: bookings by person or role and week, confirmed and tentative work kept apart, capacity net of leave ([report](docs/delivery/slices/S1.6b.md), ADR-0035). S1.7a Billing: invoice runs over fixed fees, retainers and approved time, issued invoices that never change, Arabic and English PDFs ([report](docs/delivery/slices/S1.7a.md), ADR-0036). S1.7b Payments: money received and settled against invoices, what clients owe, credit notes ([report](docs/delivery/slices/S1.7b.md), ADR-0037). S1.7c Expenses: receipts, approval and billing the client ([report](docs/delivery/slices/S1.7c.md), ADR-0038). S1.8 Egyptian e-invoicing: documents, submissions and rejections; the provider is still to be chosen ([report](docs/delivery/slices/S1.8.md), ADR-0039). S1.9 Client portal: a site of its own where clients approve work and proposals, comment, and see their invoices and statement, in the agency's colours ([report](docs/delivery/slices/S1.9.md), ADR-0040).

Try the proof slice: sign in as an Owner and open **Clients** in the sidebar (search in Arabic or English, add a client and contacts, import or export a CSV).

Next: S1.9 client portal per the roadmap (S0.2 infrastructure is deferred until cloud hosting is decided).
