# Local equivalents of the CI quality gates (docs/quality/QUALITY_GATES.md). Requires: uv, Node 22+/24, Docker.
UV ?= uv
PNPM ?= corepack pnpm
# pytest-xdist workers; each has its own database (test_northstar_gwN) and Valkey database
TEST_WORKERS ?= 4
# what `make quick` runs, e.g. TESTS=tests/test_billing.py
TESTS ?= tests
# extra Playwright arguments, e.g. E2E_ARGS=--update-snapshots=changed
E2E_ARGS ?=
.PHONY: pilot-rehearsal up down setup migrate dev api staff portal worker relay beat demo demo-code ai-eval db-backup db-restore backup files-restore restore-drill game-day quick gate e2e e2e-linux frontend-checks api-client api-client-check backend-install backend-lint backend-migrations backend-types backend-test backend-audit frontend-install frontend-lint frontend-types frontend-test frontend-build semgrep semgrep-test catalogue iac-scan image-scan dast perf-seed perf-api perf-worker perf perf-check perf-job perf-sessions ci

up:            ## start local Postgres 17, Valkey, PgBouncer, S3 (SeaweedFS), SQS (ElasticMQ), ClamAV, Mailpit
	docker compose -f infra/docker-compose.yml up -d --wait
down:
	docker compose -f infra/docker-compose.yml down

# Running Northstar on this Mac (ADR-0043: local only, no cloud). Every target uses the services from `make up`.
# DEMO=1 points the API, workers and scheduler at the demo database that `make demo` fills.
DEMO ?=
DEV_ENV = DJANGO_SETTINGS_MODULE=northstar.settings.dev $(if $(DEMO),NS_DB_NAME=northstar_demo NS_CACHE_URL=redis://127.0.0.1:6379/1)
DEMO_SEED = $(CURDIR)/.local/demo-seed.json
# who `make demo-code` prints a sign-in code for: owner, admin, hr, finance or lotus
WHO ?= owner
DB ?= northstar

setup:         ## first run: local services, dependencies, migrations and the S3 bucket
	$(MAKE) up backend-install frontend-install
	$(MAKE) migrate
migrate:       ## apply migrations as the owner role, and create the local S3 bucket
	cd backend && $(DEV_ENV) $(UV) run python manage.py migrate --database owner
	cd backend && $(DEV_ENV) $(UV) run python manage.py dev_bucket
dev: migrate   ## everything in one terminal: API, worker, relay, scheduler, staff app, portal (Ctrl-C stops all)
	$(DEV_ENV) UV=$(UV) PNPM="$(PNPM)" $(UV) run --project backend honcho -f Procfile.dev start
api:           ## the API alone: http://127.0.0.1:8001/api/v1/docs
	cd backend && $(DEV_ENV) $(UV) run python manage.py runserver 127.0.0.1:8001
staff:         ## the staff app alone: http://localhost:5173
	cd frontend && $(PNPM) --filter @northstar/staff dev
portal:        ## the client portal alone: http://localhost:5174
	cd frontend && $(PNPM) --filter @northstar/portal dev
worker:        ## Celery worker for all queues (ADR-0007); e-mail lands in Mailpit: http://127.0.0.1:8025
	cd backend && $(DEV_ENV) $(UV) run celery -A northstar worker -Q default,notify,files -l info
relay:         ## outbox relay: committed domain events -> broker (safe to run several)
	cd backend && $(DEV_ENV) $(UV) run python manage.py run_outbox_relay
beat:          ## scheduler for the daily jobs (analytics reconciliation, overdue-approval reminders); run one only
	cd backend && $(DEV_ENV) $(UV) run celery -A northstar beat -l info -s .venv/celerybeat-schedule
demo:          ## a separate demo database (northstar_demo) with three agencies; then `make dev DEMO=1`
	mkdir -p .local
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev NS_DB_NAME=northstar_demo NS_CACHE_URL=redis://127.0.0.1:6379/1 \
		$(UV) run python manage.py e2e_reset --out $(DEMO_SEED)
	@echo "Sign in at http://localhost:5173 as owner@e2e.test; password in $(DEMO_SEED); two-factor code: make demo-code"
demo-code:     ## the current two-factor code of a demo account (WHO=owner|admin|hr|finance|lotus)
	@cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev $(UV) run python manage.py demo_code --seed $(DEMO_SEED) --who $(WHO)
EVAL_ENV = DJANGO_SETTINGS_MODULE=northstar.settings.dev NS_DB_NAME=northstar_eval_e2e NS_CACHE_URL=redis://127.0.0.1:6379/12
PROVIDER ?= local
ai-eval:       ## the AI evaluation suite on its own seeded database (PROVIDER=local|claude|rehearsal; EVAL_ARGS=--only facts)
	mkdir -p .local/ai-eval
	cd backend && $(EVAL_ENV) $(UV) run python manage.py e2e_reset --out ../.local/ai-eval/seed.json
	cd backend && $(EVAL_ENV) $(UV) run python manage.py ai_eval --provider $(PROVIDER) --out ../.local/ai-eval $(EVAL_ARGS)
db-backup:     ## copy a local database to .local/backups (DB=northstar by default)
	mkdir -p .local/backups
	docker compose -f infra/docker-compose.yml exec -T postgres pg_dump -U postgres -Fc $(DB) > .local/backups/$(DB)-$$(date +%Y%m%d-%H%M%S).dump
	@ls -t .local/backups/$(DB)-*.dump | head -1
db-restore:    ## put a backup back into a local database: make db-restore FILE=.local/backups/<file>.dump [DB=northstar]
	@test -n "$(FILE)" || (echo "FILE=.local/backups/<file>.dump is required" && exit 1)
	docker compose -f infra/docker-compose.yml exec -T postgres pg_restore -U postgres --clean --if-exists --no-owner --role=ns_owner -d $(DB) < $(FILE)
backup:        ## the database and the files it needs, to .local/backups/<db>-<time> (DB=northstar by default)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev $(UV) run python manage.py backup --database $(DB) --out $(CURDIR)/.local/backups
files-restore: ## upload the files of a backup that the store is missing: make files-restore FROM=.local/backups/<db>-<time>
	@test -n "$(FROM)" || (echo "FROM=.local/backups/<db>-<time> is required" && exit 1)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev $(UV) run python manage.py backup --put-back-files $(abspath $(FROM))
game-day:      ## stop each local service in turn while two people work against `make perf-api`; what they see, in .local/drills
	python3 tools/perf/signin.py --base http://127.0.0.1:8013 --seed $(PERF_SEED) --out .local/perf/sessions.json
	python3 tools/ops/gameday.py
DRILL_DB ?= northstar_perf
LEGACY ?= $(HOME)/HR-PLatform
PILOT_SLUG ?= northstar-demo-company
PILOT_SEATS ?= 50
PILOT_ENV = DJANGO_SETTINGS_MODULE=northstar.settings.dev NS_DB_NAME=northstar_pilot NS_CACHE_URL=redis://127.0.0.1:6379/5
pilot-rehearsal: ## S1.13 part 5: a legacy company (PILOT_SLUG, its database in LEGACY/data) to people signed in, timed; report in .local/pilot (KEEP=1 keeps the database)
	cd backend && $(PILOT_ENV) $(UV) run python manage.py pilot_rehearsal --legacy-db $(LEGACY)/data/$(PILOT_SLUG).sqlite3 \
		--legacy-data $(LEGACY)/data --slug $(PILOT_SLUG) $(if $(PILOT_SEATS),--seats $(PILOT_SEATS)) --out $(CURDIR)/.local/pilot $(if $(KEEP),--keep)
restore-drill: ## G-REL-5: back up DRILL_DB and its files, restore beside the original, reconcile and time it; report in .local/drills (KEEP=1 keeps the copy)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.dev NS_DB_NAME=$(DRILL_DB) $(UV) run python manage.py restore_drill \
		--database $(DRILL_DB) --out $(CURDIR)/.local/drills $(if $(KEEP),--keep)

backend-install:
	cd backend && $(UV) sync --frozen
backend-lint:      ## G-PR-1 + G-PR-7 import boundaries
	cd backend && $(UV) run ruff format --check . && $(UV) run ruff check . && $(UV) run lint-imports --no-cache
backend-migrations: ## G-PR-10 (models and migrations agree)
	cd backend && DJANGO_SETTINGS_MODULE=northstar.settings.test $(UV) run python manage.py makemigrations --check --dry-run
backend-types:     ## G-PR-2
	cd backend && $(UV) run mypy .
backend-test:      ## G-PR-3/4/5 (needs `make up`: Postgres, Valkey, PgBouncer); whole files per worker (module fixtures)
	cd backend && NS_PGBOUNCER_PORT=6432 NS_AUDIT_COVERAGE=1 $(UV) run pytest -n $(TEST_WORKERS) --dist loadfile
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

frontend-checks:   ## DESIGN_SYSTEM §14 (tokens, contrast, palette, logical CSS), G-PR-13 (i18n), bundle budget (after build), ST-WEB-01 (CSP)
	cd frontend && $(PNPM) check:tokens && $(PNPM) check:css && $(PNPM) check:i18n && $(PNPM) check:bundle && $(PNPM) check:csp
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
# Scanners, run in containers and pinned (S1.13 part 2, ADR-0053). Trivy keeps its database in the ns-trivy-cache volume.
TOFU_IMAGE ?= ghcr.io/opentofu/opentofu:1.13.11
TRIVY_IMAGE ?= aquasec/trivy:0.77.0
ACTIONLINT_IMAGE ?= rhysd/actionlint:1.7.12
HADOLINT_IMAGE ?= hadolint/hadolint:v2.16.1
SBOM_DIR = $(CURDIR)/.local/sbom
iac-scan:          ## ST-IAC-01, ST-SCA-03: OpenTofu format, Trivy config scan (accepted: infra/.trivyignore.yaml), actionlint, hadolint, actions pinned by SHA
	docker run --rm -v "$(CURDIR)/infra/tofu":/tofu:ro -w /tofu $(TOFU_IMAGE) fmt -check -recursive .
	docker run --rm -v ns-trivy-cache:/root/.cache -v "$(CURDIR)/infra":/infra:ro $(TRIVY_IMAGE) config --quiet \
		--exit-code 1 --severity MEDIUM,HIGH,CRITICAL --ignorefile /infra/.trivyignore.yaml /infra
	docker run --rm -v "$(CURDIR)":/repo:ro -w /repo $(ACTIONLINT_IMAGE) -no-color
	for f in backend/Dockerfile frontend/Dockerfile; do docker run --rm -i $(HADOLINT_IMAGE) < $$f || exit 1; done
	@! grep -hE '^\s*(- )?uses:' .github/workflows/*.yml | grep -vE '@[0-9a-f]{40}' || { echo 'ST-SCA-03: an action is not pinned by commit SHA'; exit 1; }
image-scan:        ## ST-SCA-02: build the three images, fail on a fixable high or critical vulnerability, write their SBOMs
	docker build -q -t northstar-backend:scan backend >/dev/null
	docker build -q --build-arg APP=staff --target serve -t northstar-staff:scan frontend >/dev/null
	docker build -q --build-arg APP=portal --target serve -t northstar-portal:scan frontend >/dev/null
	mkdir -p $(SBOM_DIR)
	for i in backend staff portal; do \
		docker save northstar-$$i:scan -o $(SBOM_DIR)/$$i.tar || exit 1; \
		docker run --rm -v ns-trivy-cache:/root/.cache -v $(SBOM_DIR):/out $(TRIVY_IMAGE) image --quiet --input /out/$$i.tar \
			--scanners vuln --ignore-unfixed --severity HIGH,CRITICAL --exit-code 1 || { rm -f $(SBOM_DIR)/$$i.tar; exit 1; }; \
		docker run --rm -v ns-trivy-cache:/root/.cache -v $(SBOM_DIR):/out $(TRIVY_IMAGE) image --quiet --input /out/$$i.tar \
			--format cyclonedx --output /out/$$i.cdx.json || exit 1; \
		rm -f $(SBOM_DIR)/$$i.tar; \
	done
	@echo "SBOMs: $(SBOM_DIR)"
ZAP_IMAGE ?= zaproxy/zap-stable:2.17.1
dast:              ## ST-DAST-01, G-REL-2: ZAP baseline, signed in, against both apps and the API (slot 1); reports in .local/dast
	cd frontend && NS_E2E_SLOT=1 NS_DEV_EXTRA_HOSTS=host.docker.internal NS_PREVIEW_HOSTS=host.docker.internal \
		ZAP_IMAGE=$(ZAP_IMAGE) UV=$(UV) PNPM="$(PNPM)" $(PNPM) --filter @northstar/e2e exec playwright test -c dast.config.ts

# Performance (S1.13 part 3; TEST_STRATEGY §5): its own database, cache db, queues and ports, never the development data.
# The assistant answers with the rehearsal model, AI_SECONDS a reply (PT-4).
AI_SECONDS ?= 2
PERF_ENV = DJANGO_SETTINGS_MODULE=northstar.settings.dev NS_DB_NAME=northstar_perf NS_CACHE_URL=redis://127.0.0.1:6379/7 \
	NS_QUEUE_PREFIX=ns-perf- NS_AI_LOCAL_PROVIDER=rehearsal NS_AI_REHEARSAL_SECONDS=$(AI_SECONDS)
PERF_SEED = $(CURDIR)/.local/perf-seed.json
perf-seed:     ## the perf dataset in northstar_perf: Atlas Agency (PT-1, PT-5, PT-6), 20 billing studios (PT-2), 300 team studios (PT-3), 679 quiet studios (PT-4)
	mkdir -p .local
	cd backend && $(PERF_ENV) $(UV) run python manage.py perf_seed --out $(PERF_SEED)
K6_IMAGE ?= grafana/k6:2.4.0
PT ?= pt1-interactive
perf:          ## a load test against `make perf-api` (PT=pt1-interactive VUS=200 HOLD=30m), then G-REL-4's check; results in .local/perf
	python3 tools/perf/signin.py --base http://127.0.0.1:8013 --seed $(PERF_SEED) --out .local/perf/sessions.json
	docker run --rm -v $(CURDIR)/tools/perf:/perf:ro -v $(CURDIR)/.local:/local -e VUS -e HOLD -e RATE \
		-e PHASE_MINUTES -e LIMIT_RATE -e ASKERS $(K6_IMAGE) run --quiet /perf/$(PT).js
	python3 tools/perf/check.py $(PT)
perf-check:    ## G-REL-4: the newest run of PT against docs/quality/performance-baseline.json (RECORD=1 makes it the baseline)
	python3 tools/perf/check.py $(PT) $(if $(RECORD),--record)
perf-sessions: ## PT-3 and PT-4: open sessions for the small studios' staff in-process (thousands; no TOTP); after perf-seed
	cd backend && $(PERF_ENV) $(UV) run python manage.py perf_sessions --seed $(PERF_SEED) --out $(CURDIR)/.local/perf/team-sessions.json
JOB ?= reconcile
perf-job:      ## a scenario's job on the perf database (JOB=reconcile: PT-5, export: PT-6, numbering: after PT-2); in .local/perf
	cd backend && $(PERF_ENV) $(UV) run python manage.py perf_jobs $(JOB) --seed $(PERF_SEED) --out $(CURDIR)/.local/perf
perf-worker:   ## the perf database's worker, as a cell runs it (4 at once): builds PT-4's exports
	cd backend && $(PERF_ENV) $(UV) run celery -A northstar worker -Q default,notify,files --concurrency 4 -l warning
ORG_IN_FLIGHT ?= 4
ORG_WAITING ?= 8
WORKERS ?= 3
perf-api:      ## the API as a cell's task runs it (gunicorn, WORKERS=3 x 4 threads; WORKERS=6 for PT-4, a cell's two tasks; DEBUG off, ORG_IN_FLIGHT=4, ORG_WAITING=8) on the perf database: 127.0.0.1:8013
	cd backend && $(PERF_ENV) NS_DEBUG=0 NS_ORG_IN_FLIGHT=$(ORG_IN_FLIGHT) NS_ORG_WAITING=$(ORG_WAITING) \
		NS_DEV_EXTRA_HOSTS=host.docker.internal $(UV) run gunicorn northstar.wsgi:application \
		--bind 127.0.0.1:8013 --worker-class gthread --workers $(WORKERS) --threads 4 --timeout 30 --keep-alive 75 --no-control-socket
catalogue:         ## G-PR-6 (catalogue valid + enforced rules have tests)
	$(UV) run --project backend python docs/quality/check_catalogue.py && $(UV) run --project backend python docs/quality/check_rule_coverage.py

quick:             ## the fast loop while building (not a gate): lint, types, TESTS in parallel, frontend unit tests
	cd backend && $(UV) run ruff format --check . && $(UV) run ruff check . && $(UV) run mypy .
	cd backend && NS_PGBOUNCER_PORT=6432 $(UV) run pytest -n $(TEST_WORKERS) --dist loadfile $(TESTS)
	cd frontend && $(PNPM) -r typecheck && $(PNPM) -r lint && $(PNPM) -r --filter '!@northstar/e2e' test

gate: ci e2e-linux ## before every push to main: every CI gate, screenshots on macOS (in ci) and then on Linux

ci: backend-lint backend-migrations backend-types backend-test backend-audit frontend-lint frontend-types frontend-test frontend-build frontend-checks api-client-check e2e semgrep-test semgrep catalogue iac-scan
