# Runbooks: running Northstar on this Mac

What to do when something goes wrong while Northstar runs locally (ADR-0043). The disaster scenarios are RELIABILITY_AND_DR_PLAN §5; the cloud procedures (restoring an RDS instance, rolling back a deploy, rotating secrets) are in [DEPLOYMENT_RUNBOOK](DEPLOYMENT_RUNBOOK.md) and apply once hosting is approved. Commands run from the repository's folder.

## 1. Where to look first

| Question | How |
| --- | --- |
| Are the services up? | `docker ps --filter name=northstar-local` (PostgreSQL, PgBouncer, Valkey, S3, the queue, ClamAV, Mailpit); `make up` starts any that stopped |
| Is the API up? | `curl http://127.0.0.1:8001/api/v1/health` (`make dev`) |
| What went wrong? | The terminal of `make dev`: every process logs there, without personal data (ST-SEC-02). Search for `ERROR`, `unavailable` or `refused` |
| Did an e-mail go out? | Mailpit: http://127.0.0.1:8025 |
| Are jobs waiting? | `docker compose -f infra/docker-compose.yml exec postgres psql -U postgres -d northstar -c "select event_type, count(*) from kernel_outboxevent where published_at is null group by 1"`: events and jobs the relay has not sent yet |

`make dev` runs the API, the worker, the relay, the scheduler and both apps together: when one of them stops, all of them stop. Start it again with `make dev`.

## 2. Backups

| When | What |
| --- | --- |
| Every working day | `make backup`: the database and the files it needs (uploads, exports ready to download), to `.local/backups/northstar-<time>/`. Copy the folder off the Mac (an external disk): a backup on the same disk is lost with it |
| Before anything risky (an import, a migration you are unsure of) | `make backup` |
| Every quarter, and before a release | `make restore-drill` (G-REL-5), then add the result to [RESTORE_DRILLS](../quality/RESTORE_DRILLS.md) |

Keep the last 7 daily backups and one a month for a year (RELIABILITY_AND_DR_PLAN §4). On this Mac the recovery point is the last backup: what changed after it is lost when it is restored (ADR-0056).

## 3. Restoring the database after damage (scenario C)

For data damaged by a mistake, a bad import or a bad migration. Always restore **beside** the damaged database and switch only when the copy is checked: the damaged one is the evidence.

1. **Stop writes.** Stop `make dev` (Ctrl-C). Note the time.
2. **Keep the damaged state.** `make backup` (it is the evidence, and what you may need rows from).
3. **Restore the last good backup beside it:**

   ```bash
   docker compose -f infra/docker-compose.yml exec postgres createdb -U postgres -O ns_owner northstar_restore
   make db-restore DB=northstar_restore FILE=.local/backups/northstar-<time>/database.dump
   ```

4. **Check the copy.** `NS_DB_NAME=northstar_restore make dev`, sign in, and look at what was damaged. `cd backend && NS_DB_NAME=northstar_restore uv run python manage.py showmigrations | grep "\[ \]"` must list nothing; if the code is newer than the backup, run `NS_DB_NAME=northstar_restore make migrate`.
5. **Switch.** Stop `make dev`, then:

   ```bash
   docker compose -f infra/docker-compose.yml restart pgbouncer   # drops its connections
   docker compose -f infra/docker-compose.yml exec postgres psql -U postgres -c "ALTER DATABASE northstar RENAME TO northstar_damaged_<yyyymmdd>" -c "ALTER DATABASE northstar_restore RENAME TO northstar"
   ```

6. **Put back missing files** (an upload deleted from the store): `make files-restore FROM=.local/backups/northstar-<time>`. It uploads only what the store is missing.
7. **Start again** with `make dev`. Tell the people affected what was lost: everything after the backup's time.
8. **Afterwards:** keep `northstar_damaged_<date>` for 7 days, then drop it. Record the times against RPO and RTO.

**Only one organization's records were deleted (scenario F):** do steps 2 and 3, do not switch, and copy that organization's rows back from `northstar_restore` with the owner role (`psql -U ns_owner`), table by table, filtered by `organization_id`. There is no tool for this in R1; it needs care with the order of foreign keys. Drop `northstar_restore` afterwards.

## 4. A service is down

What people saw in the game day of 14 Dec 2026 (`make game-day`; ADR-0057), and what to do. For every row: `make up` starts the service again.

| Service | What people see | What to do, and after |
| --- | --- | --- |
| **PostgreSQL** or **PgBouncer** | Nothing works: the API answers 500 or does not answer | `make up`; then `make dev`. If PostgreSQL does not start, its volume may be damaged: §3 with the last backup |
| **Valkey** | Everything works, as fast for one person (the game day's probes: 20 to 90 ms); under load the database answers what the cache did. The limits are open (per minute, in flight, the assistant's three at a time, allauth's sign-in attempts) | `make up`. Nothing to repair: the cache refills by itself |
| **The queue** (ElasticMQ) | Everything people do works. Jobs asked for meanwhile wait in the outbox; e-mail is sent at once | `make up`, then **stop and start `make dev`**: the local queue loses its queues and the jobs in them when it restarts, and the worker cannot read new ones (ADR-0057). Then: (1) the outbox check of §1 drops to 0 within a minute; (2) an export left `queued` or `running` for more than 15 minutes is stuck: mark it failed (below) and ask again; (3) a file left `scanning` for more than 30 minutes: send its scan again (below) |
| **File storage** (SeaweedFS) | Uploads and downloads fail with an error; everything else works | `make up`. The files are on its volume. If they are gone, `make files-restore FROM=<the last backup>` |
| **Mailpit** (e-mail) | Nothing; e-mail waits | `make up`. The worker retries each message for hours (10 tries) |
| **ClamAV** | Uploads stay "being checked" | `make up`. Each scan is retried for hours (30 tries); the files become available by themselves |
| **The AI model** (Ollama) | The assistant says it is unavailable; nothing else changes | Start Ollama again |

Stuck jobs after a queue restart (the database's owner role, through `psql -U ns_owner -d northstar`):

```sql
-- an export that will never finish: the Owner can then ask again
UPDATE lifecycle_export SET status = 'failed', error = 'lifecycle.export_failed', finished_at = now()
 WHERE status IN ('queued', 'running') AND requested_at < now() - interval '15 minutes';
-- the files whose scan was lost
SELECT id, organization_id FROM files_file WHERE status = 'scanning' AND created_at < now() - interval '30 minutes';
```

For each file listed: `cd backend && uv run python manage.py shell -c "from contexts.files.tasks import scan_file; scan_file.delay('<id>', organization_id='<organization_id>')"`.

## 5. Someone sees "try again"

| What they see | Code | Why | What to do |
| --- | --- | --- | --- |
| "Too many requests" | `rate_limited` | More than 1,200 requests a minute from one person or 6,000 from the organization, or more than 4 of the organization's requests served at once and 8 waiting (ADR-0052, ADR-0055). The log says which: `in-flight limit: <organization> refused, …` | Usually a script or a stuck page: find it. For an organization that is genuinely bigger, raise `NS_ORG_IN_FLIGHT` and `NS_ORG_WAITING` (a cell: `org_in_flight`, `org_waiting`), then run PT-1 and PT-4 again |
| "The assistant is answering other questions" | `ai.busy` | Three of the organization's questions are being answered | Wait a moment. `NS_AI_AT_ONCE` sets the number |
| "An export was prepared less than an hour ago" | `export.too_soon` | One export an hour | Download the ready one |

## 6. A security incident

Follow SECURITY_ARCHITECTURE §10 (triage, contain, eradicate, recover, notify). On this Mac, to contain:

| Step | How |
| --- | --- |
| Stop everything | Ctrl-C in `make dev` |
| Sign everyone out | `docker compose -f infra/docker-compose.yml exec postgres psql -U postgres -d northstar -c "DELETE FROM django_session"` |
| Turn the assistant off for everyone | Start again with `NS_AI_OFF=1 make dev` |
| End support access | As an Owner: Administration, Support access, End access now (the API's `POST /api/v1/support-access-requests/{id}/revoke`) |
| Keep the evidence | `make backup` before changing anything; the audit log is in the database |

The field-encryption keys (ADR-0031) are not rotated by any tool in R1: do not change `NS_FIELD_KEYS` without the re-encryption step, or the identity numbers become unreadable.

## 7. Drills

| Drill | How | When |
| --- | --- | --- |
| Restore (G-REL-5) | `make restore-drill` | Each quarter and before each release; record in RESTORE_DRILLS |
| Game day (outages) | `make perf-api` and `make perf-worker` in their own terminals, then `make game-day`; afterwards stop and start `make perf-worker` (the queue restarted) | Each quarter; a change in this page's §4 table is a finding |
