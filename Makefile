# Local equivalents of the CI quality gates (docs/quality/QUALITY_GATES.md). Requires: uv, Node 22+/24, Docker.
UV ?= uv
PNPM ?= corepack pnpm
.PHONY: up down backend-install backend-lint backend-migrations backend-types backend-test backend-audit frontend-install frontend-lint frontend-types frontend-test frontend-build semgrep semgrep-test catalogue ci

up:            ## start local Postgres 17 / Valkey / MinIO / ElasticMQ
	docker compose -f infra/docker-compose.yml up -d --wait
down:
	docker compose -f infra/docker-compose.yml down

backend-install:
	cd backend && $(UV) sync --frozen
backend-lint:      ## G-PR-1 + G-PR-7 import boundaries
	cd backend && $(UV) run ruff format --check . && $(UV) run ruff check . && $(UV) run lint-imports --no-cache
backend-migrations: ## G-PR-10 (models and migrations agree)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.test $(UV) run python manage.py makemigrations --check --dry-run
backend-types:     ## G-PR-2
	cd backend && $(UV) run mypy .
backend-test:      ## G-PR-3/4 (needs Postgres: make up)
	cd backend && $(UV) run pytest
backend-audit:     ## G-PR-11 (SCA)
	cd backend && $(UV) export --frozen --no-hashes --format requirements-txt -o .venv/audit-requirements.txt && $(UV) run pip-audit -r .venv/audit-requirements.txt --strict

frontend-install:
	cd frontend && $(PNPM) install --frozen-lockfile
frontend-lint:
	cd frontend && $(PNPM) -r lint && $(PNPM) format:check
frontend-types:
	cd frontend && $(PNPM) -r typecheck
frontend-test:
	cd frontend && $(PNPM) -r test
frontend-build:
	cd frontend && $(PNPM) -r build

semgrep-test:      ## custom rules self-test (must be 14/14)
	$(UV) tool run semgrep@1.187.0 --test --metrics=off tools/semgrep
semgrep:           ## G-PR-11 (SAST, custom rules)
	$(UV) tool run semgrep@1.187.0 --metrics=off --error --config tools/semgrep/northstar-python.yaml --config tools/semgrep/northstar-frontend.yaml backend frontend/apps frontend/packages --exclude .venv --exclude node_modules --exclude dist
catalogue:         ## G-PR-6 (catalogue valid + enforced rules have tests)
	$(UV) run --project backend python docs/quality/check_catalogue.py && $(UV) run --project backend python docs/quality/check_rule_coverage.py

ci: backend-lint backend-migrations backend-types backend-test backend-audit frontend-lint frontend-types frontend-test frontend-build semgrep-test semgrep catalogue
