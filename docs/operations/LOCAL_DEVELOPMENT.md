# Running Northstar locally

Northstar runs entirely on this Mac (ADR-0043). Nothing is hosted in the cloud, and nothing costs money to run.

## What you need once

- **Docker Desktop**, running.
- **uv** (Python): `brew install uv`.
- **Node.js 22.12 or later**, with corepack: `brew install node`.
- **Pango**, for PDFs: `brew install pango`.
- About **10 GB of free disk** for the images, the databases and the dependencies.

## First run

From the repository folder:

```bash
cp .env.example .env    # local values only; never commit .env
make setup              # starts the local services, installs dependencies, migrates, creates the file bucket
```

`make setup` starts these services in Docker:
- PostgreSQL 17 and PgBouncer;
- Valkey;
- ElasticMQ (queues);
- SeaweedFS (files);
- ClamAV (malware scanning);
- Mailpit (e-mail).

## Every day

```bash
make up                 # start the local services (if Docker was restarted)
make dev                # everything in one terminal; Ctrl-C stops it all
```

`make dev` starts:

| Process | What it is | Address |
| --- | --- | --- |
| api | The API (Django) | http://127.0.0.1:8001/api/v1/docs |
| staff | The staff app | http://localhost:5173 |
| portal | The client portal | http://localhost:5174 |
| worker | Background work: e-mail, file scans, event handlers | — |
| relay | Moves saved events to the worker | — |
| beat | The daily jobs (analytics check, overdue-approval reminders) | — |

**E-mail** never leaves the Mac. Read every message, including sign-up links, in Mailpit at http://127.0.0.1:8025.

To run a single process in its own terminal instead, use `make api`, `make staff`, `make portal`, `make worker`, `make relay` or `make beat`.

## Your own data

1. Open http://localhost:5173/account/signup.
2. Confirm the e-mail address from Mailpit.
3. Sign in, and create your organization.

Owners must turn on two-factor authentication with any authenticator app.

## Demo data

The demo is a separate database, `northstar_demo`, with three agencies. Nile Creative has clients, deals, proposals, projects, time, invoices, expenses and Insights. Lotus Agency has portal clients.

```bash
make demo               # (re)creates the demo database; your own data is not touched
make dev DEMO=1         # run everything against the demo database
make demo-code          # the owner's current two-factor code (WHO=admin|hr|finance|lotus for others)
```

Sign in at http://localhost:5173 as `owner@e2e.test`. The password is in `.local/demo-seed.json`.

## Backups

```bash
make backup                                       # the database and its files, to .local/backups/<db>-<time>/
make db-backup                                    # the database alone, to .local/backups/
make db-restore FILE=.local/backups/<file>.dump   # puts a backup back (replaces what is there)
make files-restore FROM=.local/backups/<db>-<time> # uploads the backup's files the store is missing
```

Add `DB=northstar_demo` to back up or restore the demo database instead.

`make restore-drill` (G-REL-5) backs up the perf database and the files it needs, restores the copy beside it as `northstar_perf_restore`, checks that nothing was lost and times it; `DRILL_DB=<name>` drills another database. Record each drill in [RESTORE_DRILLS](../quality/RESTORE_DRILLS.md).

`make game-day` stops each local service in turn while two people work against `make perf-api` and records what they see. What to do when something is down or damaged: [RUNBOOKS](RUNBOOKS.md).

`make pilot-rehearsal` moves a legacy company (`PILOT_SLUG`, from `LEGACY=~/HR-PLatform`, never changed) into a fresh `northstar_pilot` database and signs one person of each role in; the report, without personal details, is in `.local/pilot` ([MIGRATION_STRATEGY §7](../migration/MIGRATION_STRATEGY.md)).

## Checks

```bash
make quick              # while working: lint, types and tests (TESTS=tests/test_x.py for one area)
make ci                 # every quality gate, as CI runs them, including the browser tests
make gate               # make ci, then the browser tests again in the Linux image (before pushing to main)
make iac-scan           # infrastructure code, workflows and Dockerfiles (part of make ci)
make image-scan         # before a release: build the three images, scan them, SBOMs to .local/sbom
make dast               # before a release: OWASP ZAP baseline, signed in, reports to .local/dast
```

Performance scenarios (PT-1 to PT-6) run on their own dataset, server, worker and queues: see [PERFORMANCE_BASELINE](../quality/PERFORMANCE_BASELINE.md#how-to-run).

## Stopping

- `Ctrl-C` stops `make dev`.
- `make down` stops the Docker services. The data stays in Docker volumes.

## Paid services

None is needed to run or test Northstar. ADR-0043 lists every external service, its free local alternative, and the few things that genuinely need one, for example submitting real e-invoices to the tax authority.
