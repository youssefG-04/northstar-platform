# ADR-0057: Working through a service outage

- **Status:** Accepted (14 Dec 2026, with slice S1.13 part 4). Its decisions are S1.13 decisions 45 to 48, confirmed by the user on 14 Dec 2026.
- **Rules:** RELIABILITY_AND_DR_PLAN §2 (graceful degradation: the core keeps working when a dependency is down) and §6 (game days); ADR-0008 (Valkey holds no record); ADR-0007 (jobs, the outbox); ADR-0052 and ADR-0055 (limits open when Valkey is down).
- **Context documents:** [RUNBOOKS](../operations/RUNBOOKS.md), ADR-0028 (the local stand-ins), ADR-0056 (the restore drill).

## Context

RELIABILITY_AND_DR_PLAN §2 says what people should see when each dependency is down: the core keeps working. The S1.13 part 4 game day checked it on this Mac (`make game-day`). Each local service was stopped in turn while a project manager read their pages, added a task and logged time, and the Owner downloaded an export. The results:

- **Valkey down: every request failed with 500**, sign-in included. The permissions of the person signed in are cached in Valkey, and allauth keeps its sign-in limits there; both read the cache with no fallback. The plan expected higher latency, not an outage.
- **The queue down: everything people did still worked**, but only because nothing they did sent a job. Sending one with the queue down raises after about a second. An export asked for, or an upload completed, sends its job after the change is saved, so the request would fail after the change was saved, and the export would stay "queued" for good (blocking the next one) or the file stay "scanning".
- **File storage down:** downloads failed and everything else worked, as planned. **E-mail and malware scanning down:** nothing people saw changed, as planned.
- **The worker after the local queue restarted:** the local queue (ElasticMQ) keeps its queues in memory, so a restart deletes them and the jobs in them. The worker then polled queues that no longer existed, and kombu 5.7's SQS transport failed (`'list' object has no attribute 'get'`): once the worker stopped, once it stayed up without reading the queue. Amazon SQS keeps its queues, so a cell does not meet this. A cell's container service also replaces a worker that stops.

## Decision

1. **The cache never takes a request down** (`kernel/cache.py`, `TolerantRedisCache`, in every environment, the tests included):
   - when Valkey cannot be reached, the cache behaves as an empty one that keeps nothing: reads miss and are answered from the database, so the person's permissions are read from the database;
   - `add` succeeds and a count starts from nothing, so every limit kept in the cache is open, as ADR-0052 and ADR-0055 decided for theirs (allauth's sign-in limits included, until Valkey is back);
   - a call gives up after half a second, and the outage is logged at most once every ten seconds (the in-flight limiter's warnings too).
2. **A job asked for by a change is sent after the change is saved, and kept in the outbox when the queue is down** (`kernel.jobs.send_after_commit`). The request succeeds. The job is written to the outbox as `kernel.job_waiting`, and the relay sends it once the queue takes messages again: it already retries until it can. The export's build and the upload's scan use it.
3. **E-mail is sent at once when the queue is down** (`QueuedEmailBackend`), instead of failing. While the queue is down, a request that sends e-mail takes longer than one that does not.
4. **The kombu failure is not patched here.** Locally, the worker, relay and scheduler are started again after the queue restarts, and the jobs that were in the queue are lost: RUNBOOKS says what to check. The outbox keeps every domain event and every waiting job across a queue restart.
5. **`make game-day` is part of the quarterly game day** (RELIABILITY_AND_DR_PLAN §6). The report is written to `.local/drills`, and the findings to [RUNBOOKS](../operations/RUNBOOKS.md).

## Consequences

- With Valkey down, people keep working: what the cache held is read from the database (the game day's probes were no slower for one person; under load the database does more work). The rate limits, the in-flight limit, the assistant's three at a time and allauth's sign-in limits are open until it is back.
- With the queue down, people keep working, and no job they asked for is lost.
- The tests run on the same tolerant cache, so a test can no longer fail because Valkey is down. The game day is what checks the outage.
- RELIABILITY_AND_DR_PLAN §2 said rate limits "switch to a conservative local fallback" when Valkey is down. ADR-0052 decided they stay open instead (confirmed 12 Dec 2026), and the plan now says so.
