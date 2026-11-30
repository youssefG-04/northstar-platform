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

Requirements: Docker, [uv](https://docs.astral.sh/uv/) 0.13+, Node.js 22.12+ (CI uses 24) with corepack.

```bash
cp .env.example .env               # local-only values; never commit .env
make up                            # PostgreSQL 17 on 127.0.0.1:5433 + Valkey
make backend-install frontend-install
make ci                            # runs the same quality gates as CI
cd backend && uv run python manage.py runserver   # API: http://127.0.0.1:8000/api/v1/health  (docs: /api/v1/docs)
cd frontend && corepack pnpm --filter @northstar/staff dev
```

## Quality gates

[`.github/workflows/ci.yml`](.github/workflows/ci.yml) and `make ci` enforce the gates in [docs/quality/QUALITY_GATES.md](docs/quality/QUALITY_GATES.md):

- formatting and lint;
- strict types;
- tests;
- dependency audits;
- custom Semgrep rules and their self-tests;
- secret scanning;
- business-rule catalogue validation and rule-ID coverage.

A feature is done only when it meets the Definition of Done ([ACCEPTANCE_CRITERIA §1](docs/quality/ACCEPTANCE_CRITERIA.md)).

## Status

**Completed slices:** S0.1 repository and CI ([report](docs/delivery/slices/S0.1.md)); S0.3 tenancy kernel ([report](docs/delivery/slices/S0.3.md)); S0.4 identity and policy ([report](docs/delivery/slices/S0.4.md)).

Next: S0.3, the tenancy kernel (row-level security, composite foreign keys, isolation test generator).
