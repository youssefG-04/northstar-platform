# Local equivalents of the CI quality gates (docs/quality/QUALITY_GATES.md). Requires: uv, Node 22+/24, Docker.
UV ?= uv
PNPM ?= corepack pnpm
# pytest-xdist workers; each has its own database (test_northstar_gwN) and Valkey database
TEST_WORKERS ?= 4
# what `make quick` runs, e.g. TESTS=tests/test_billing.py
TESTS ?= tests
# extra Playwright arguments, e.g. E2E_ARGS=--update-snapshots=changed
E2E_ARGS ?=
.PHONY: up down worker relay quick gate e2e e2e-linux frontend-checks api-client api-client-check backend-install backend-lint backend-migrations backend-types backend-test backend-audit frontend-install frontend-lint frontend-types frontend-test frontend-build semgrep semgrep-test catalogue ci

up:            ## start local Postgres 17, Valkey, PgBouncer, S3 (SeaweedFS), SQS (ElasticMQ), ClamAV, Mailpit
	docker compose -f infra/docker-compose.yml up -d --wait
down:
	docker compose -f infra/docker-compose.yml down
worker:        ## Celery worker for all queues (ADR-0007); e-mail lands in Mailpit: http://127.0.0.1:8025
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev $(UV) run celery -A northstar worker -Q default,notify,files -l info
relay:         ## outbox relay: committed domain events -> broker (safe to run several)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev $(UV) run python manage.py run_outbox_relay

backend-install:
	cd backend && $(UV) sync --frozen
backend-lint:      ## G-PR-1 + G-PR-7 import boundaries
	cd backend && $(UV) run ruff format --check . && $(UV) run ruff check . && $(UV) run lint-imports --no-cache
backend-migrations: ## G-PR-10 (models and migrations agree)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.test $(UV) run python manage.py makemigrations --check --dry-run
backend-types:     ## G-PR-2
	cd backend && $(UV) run mypy .
backend-test:      ## G-PR-3/4/5 (needs `make up`: Postgres, Valkey, PgBouncer); whole files per worker (module fixtures)
	cd backend && NS_PGBOUNCER_PORT=6432 $(UV) run pytest -n $(TEST_WORKERS) --dist loadfile
backend-audit:     ## G-PR-11 (SCA)
	cd backend && $(UV) export --frozen --no-hashes --format requirements-txt -o .venv/audit-requirements.txt && $(UV) run pip-audit -r .venv/audit-requirements.txt --strict

api-client:        ## regenerate frontend/packages/api-client from the backend OpenAPI document (production settings)
	cd backend && DJANGO_SECRET_KEY=schema-export NS_DB_PASSWORD=x NS_DB_OWNER_PASSWORD=x $(UV) run python -c "import json, django, os; os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'northstar.settings.base'); django.setup(); from northstar.api import api; print(json.dumps(api.get_openapi_schema(path_prefix='/api/v1'), indent=2, sort_keys=True))" > ../frontend/packages/api-client/openapi.json
	cd frontend && $(PNPM) --filter @northstar/api-client generate && $(PNPM) exec prettier --write packages/api-client/src/schema.d.ts packages/api-client/openapi.json >/dev/null
api-client-check:  ## G-PR-8: the committed client matches the backend contract
	$(MAKE) api-client && git diff --exit-code -- frontend/packages/api-client/openapi.json frontend/packages/api-client/src/schema.d.ts

frontend-install:
	cd frontend && $(PNPM) install --frozen-lockfile
frontend-lint:
	cd frontend && $(PNPM) -r lint && $(PNPM) format:check
frontend-types:
	cd frontend && $(PNPM) -r typecheck
frontend-test:     ## unit and component tests (the e2e package runs in `make e2e`)
	cd frontend && $(PNPM) -r --filter '!@northstar/e2e' test
frontend-build:
	cd frontend && $(PNPM) -r build

frontend-checks:   ## DESIGN_SYSTEM §14 (tokens, contrast, palette, logical CSS), G-PR-13 (i18n), bundle budget (after build)
	cd frontend && $(PNPM) check:tokens && $(PNPM) check:css && $(PNPM) check:i18n && $(PNPM) check:bundle
e2e:               ## G-PR-12/14: Playwright on a fresh e2e database (axe + visual, EN/AR x light/dark x desktop/mobile)
	cd frontend && UV=$(UV) PNPM="$(PNPM)" $(PNPM) --filter @northstar/e2e test $(E2E_ARGS)
PLAYWRIGHT_IMAGE ?= mcr.microsoft.com/playwright:v1.65.1-noble
# one per parallel run: with NS_E2E_SLOT=1, use e.g. PW_SERVER_PORT=3565
PW_SERVER_PORT ?= 3555
e2e-linux:         ## the same suite with the browser in the official Linux image (Linux baselines, identical to CI)
	docker rm -f ns-playwright-$(PW_SERVER_PORT) >/dev/null 2>&1 || true
	docker run -d --rm --init --name ns-playwright-$(PW_SERVER_PORT) -p 127.0.0.1:$(PW_SERVER_PORT):3555 $(PLAYWRIGHT_IMAGE) \
		/bin/sh -c "npx -y playwright@1.65.1 run-server --port 3555 --host 0.0.0.0" >/dev/null
	sleep 8
	cd frontend && UV=$(UV) PNPM="$(PNPM)" PW_REMOTE_WS=ws://127.0.0.1:$(PW_SERVER_PORT)/ $(PNPM) --filter @northstar/e2e test $(E2E_ARGS); \
		status=$$?; docker rm -f ns-playwright-$(PW_SERVER_PORT) >/dev/null 2>&1; exit $$status

semgrep-test:      ## custom rules self-test (must be 14/14)
	$(UV) tool run semgrep@1.187.0 --test --metrics=off tools/semgrep
semgrep:           ## G-PR-11 (SAST, custom rules)
	$(UV) tool run semgrep@1.187.0 --metrics=off --error --config tools/semgrep/northstar-python.yaml --config tools/semgrep/northstar-frontend.yaml backend frontend/apps frontend/packages --exclude .venv --exclude node_modules --exclude dist
catalogue:         ## G-PR-6 (catalogue valid + enforced rules have tests)
	$(UV) run --project backend python docs/quality/check_catalogue.py && $(UV) run --project backend python docs/quality/check_rule_coverage.py

quick:             ## the fast loop while building (not a gate): lint, types, TESTS in parallel, frontend unit tests
	cd backend && $(UV) run ruff format --check . && $(UV) run ruff check . && $(UV) run mypy .
	cd backend && NS_PGBOUNCER_PORT=6432 $(UV) run pytest -n $(TEST_WORKERS) --dist loadfile $(TESTS)
	cd frontend && $(PNPM) -r typecheck && $(PNPM) -r lint && $(PNPM) -r --filter '!@northstar/e2e' test

gate: ci e2e-linux ## before every push to main: every CI gate, screenshots on macOS (in ci) and then on Linux

ci: backend-lint backend-migrations backend-types backend-test backend-audit frontend-lint frontend-types frontend-test frontend-build frontend-checks api-client-check e2e semgrep-test semgrep catalogue
