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

Signing in takes only the e-mail address and the password (no two-factor code since S1.14).

## Demo data

The demo is a separate database, `northstar_demo`, holding **Horus Creative**, a Cairo agency of 26 people that went live on Northstar thirteen weeks before the day `make demo` runs. Its three months are replayed day by day through the product's own use cases, with the clock set to each moment, so every record, approval, audit entry and notification carries the day it happened (`devtools/management/commands/demo_agency.py`):

- **Set-up week:** departments and teams, people with positions and managers, the catalogue, rate card and cost rates, a project template, and three clients with running agreements (Cleopatra Cosmetics and PayNile on retainers, Luxor Hotels hourly).
- **Every working day:** time logged on the tasks people were given; work handed in, reviewed and sent to the client's portal, where it is approved; sales calls; leads moving on; payments received.
- **Every week and month:** timesheets handed in on Thursday and approved on Sunday (one sent back once); the retainers' content planned and the invoice run issued at each month's start (one invoice left overdue, one part-paid).
- **Now and then:** leave (one refused), expenses (one refused), two deals won through proposals (one with a discount the sales director approved), one lost, a change order the client accepted in the portal, a campaign, the schedule for the weeks ahead.
- **Today:** this week's timesheets wait for approval (one designer has not handed in), a post waits for the client, concepts wait for review, a leave request and two expenses wait for a decision, a proposal waits for the client, and this week's notifications are unread.

```bash
make demo               # (re)creates the demo database; your own data is not touched (about a minute)
make dev DEMO=1         # run everything against the demo database
```

Sign in to the staff app at http://localhost:5173 with any of these, and the password in `.local/demo-seed.json` (the same for everyone):

| Who | E-mail | Role |
| --- | --- | --- |
| Karim Mansour | `karim@horus.example` | Owner |
| Dina Farouk | `dina@horus.example` | Agency Admin |
| Hesham Aly | `hesham@horus.example` | Executive |
| Rania Samir | `rania@horus.example` | Operations Manager |
| Tarek Nabil, Yasmin Adel, Mostafa Hamdy | `tarek@`, `yasmin@`, `mostafa@horus.example` | Sales Director, Sales Manager, Sales Team Lead |
| Nour El-Din Saad, Laila Mahmoud | `nour@`, `laila@horus.example` | Sales Reps |
| Heba Fathy, Amr Gamal | `heba@`, `amr@horus.example` | Account Managers |
| Sherif Mounir, Mariam Saeed | `sherif@`, `mariam@horus.example` | Project Managers |
| Ahmed Ragab | `ahmed@horus.example` | Department Head (Creative) |
| Mai Hassan, Khaled Ibrahim | `mai@`, `khaled@horus.example` | Team Leads (Design, Video) |
| Omar, Salma, Fady, Hana, Bassem, Reem | `omar@`, `salma@`, `fady@`, `hana@`, `bassem@`, `reem@horus.example` | Team Members (designers, editors, copywriter) |
| Samia Lotfy, Walid Shawky | `samia@`, `walid@horus.example` | Finance Manager, Finance Staff |
| Noha Zaki | `noha@horus.example` | HR Manager |
| Youssef Ezz | `youssef@horus.example` | Contractor (no project work: R1 gives tasks to staff only) |

Clients sign in to the portal at http://localhost:5174 as `nadine@cleopatra.example`, `sara@paynile.example` or `ingy@mansoura.example`, with the same password.

The browser tests' agencies (Nile Creative, Lotus Agency and their twins) are seeded by `e2e_reset` into the test database, not the demo one.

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
