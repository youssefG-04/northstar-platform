# ADR-0003: Backend on Python with Django, and a typed API through Django Ninja

- **Status:** Accepted (Gate 4 proposal)

## Context

The evaluation is in TECHNOLOGY_STACK_EVALUATION §2. Weighted scores: Django 4.40, ASP.NET Core 3.85, FastAPI 3.70, Laravel 3.70, NestJS 3.60, Go 3.05.

## Decision

- **Language:** Python, on the current stable version supported by Django. The version is pinned at Gate 7.
- **Framework:** **Django** on its current LTS line. We upgrade from LTS to LTS on a planned schedule.
- **API layer:** **Django Ninja**, which provides Pydantic request and response schemas and an OpenAPI 3 contract. The frontend client is generated from that contract (ADR-0019).
- **Admin:** the Django admin is used **only** as the platform-operator back office. It is behind SSO and MFA on the vendor network, and it has no tenant-data views unless a break-glass grant exists (SOD-7). It is never exposed to tenants.
- **Conventions:**
  - Type hints with mypy or pyright in CI.
  - ruff for formatting and linting.
  - Domain rules live in plain Python services that are testable without HTTP.
  - Views stay thin.

## Alternatives considered

- **FastAPI with SQLAlchemy:** more assembly of security-critical parts.
- **NestJS:** porting all the legacy rules to TypeScript, and a thinner ecosystem for Arabic PDFs and documents.
- **ASP.NET Core, Laravel, Go:** see the evaluation.

## Consequences

- We gain fast delivery of CRUD and workflow features, mature migrations and i18n, and the strongest AI and document ecosystem.
- Long-running async work (AI streaming) needs ASGI views and/or workers.
- Django Ninja has a smaller maintainer base than Django REST Framework. Mitigation: it is a thin layer and could be replaced.

## Revisit triggers

- Python hiring fails.
- Measured performance limits cannot be solved by scaling out or optimizing queries.
