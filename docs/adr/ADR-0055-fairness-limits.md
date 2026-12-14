# ADR-0055: Fairness limits between organizations

- **Status:** Proposed (14 Dec 2026, with slice S1.13 part 3c, under the continuous-execution mode the user set on 3 Dec 2026). Its decisions are S1.13 decisions 32 to 36. The user chose how a request over its organization's limit is handled (point 2: it waits a moment) on 14 Dec 2026; the rest wait for the user's confirmation.
- **Rules:** SECURITY_TEST_PLAN ST-DOS-01 and ST-DOS-02 (TM-21); TEST_STRATEGY §5, PT-4; MULTI_TENANCY_DESIGN §5 (noisy neighbours); SECURITY_CONTROLS_MATRIX SC-09.
- **Context documents:** ADR-0052 (the rate limits, point 3), ADR-0045 (the AI assistant), ADR-0048 (the organization's export), ADR-0054 (performance testing), [PERFORMANCE_BASELINE](../quality/PERFORMANCE_BASELINE.md).

## Context

ADR-0052 limited each person to 1,200 API requests a minute and each organization to 6,000. PT-4 was to show whether one organization can slow the others, and whether those limits need tuning. Its first runs, on 13 and 14 Dec 2026, found three ways one organization can, each within every limit:

- **The assistant.** A question holds one of the API's threads for as long as the model works: seconds, up to minutes. The monthly cap bounds how many questions a month, not how many at once, so an organization's people could hold every thread of the cell.
- **Costly requests.** One organization opening its home page 110 times a second took every thread of the cell and the database's processors. The other organizations' p95 rose from under 300 ms to 37 s, and the organization never reached its 6,000 a minute, because the cell could not serve that many. A count a minute does not bound what requests cost.
- **Exports one after the other.** Exports run one at a time, but an Owner asking again as soon as one is ready kept the worker reading every row of the organization: the others' p95 rose from 242 ms to 921 ms.

Limiting requests in flight to 8 per organization brought the costly-request case to 8.2 s; 4 to 176 ms and 2 to 120 ms, against about 80 ms without the flood. The database's processors, not the API's threads, are what an organization must not take. At 4, though, Atlas Agency's own busy moments (200 people at work, 1.3 requests in flight on average) would sometimes pass the limit.

So a request over the limit waits a moment (the user's choice). The first form, 4 waiting and each waiting request looking for a place every 20 ms, refused 0.73% of Atlas's PT-1 requests: a request that had just arrived could take a place freed while others waited, so a waiting one could wait the whole 2 seconds and keep its waiting place. Served in turn, with 8 waiting places, 0.015% were refused and Atlas's reads were quicker than with no limit on the same day (p95 85 ms against 130 ms): the limit also stops Atlas's own requests from crowding the database. A waiting request holds an API thread, though: on one API task's 12 threads, 4 served and 8 waiting is every thread, and the others' p95 rose to 2.6 s while Atlas sent costly requests. A cell runs at least two tasks, 24 threads; there the others' p95 stayed under 300 ms.

The same runs found that a worker on macOS could not build an organization's export or send e-mail: billiard 4.3 starts the pool's processes as fresh interpreters there, and they knew only the tasks imported while Django starts. Linux cells fork, so they were not affected.

## Decision

1. **An organization's questions to the assistant are answered at most three at a time** (`NS_AI_AT_ONCE`, `contexts/ai/application/answering.py`):
   - receipt readings count the same way;
   - the slots are kept in Valkey for the whole cell; a question asked while all three are taken is answered at once with 429 `ai.busy` ("try again in a moment"), and nothing is saved or counted;
   - a slot is freed when its answer ends and expires on its own if the process holding it dies;
   - when Valkey cannot be reached, questions go through.
2. **An organization may have at most 4 requests being served at once across the cell, and 8 more waiting a moment for a place, in turn** (`NS_ORG_IN_FLIGHT`, `NS_ORG_WAITING`, `NS_ORG_WAIT_SECONDS`, `kernel/ratelimit.py`):
   - a request over the limit waits up to 2 seconds for a place, so a busy moment is delayed, not refused (the user's choice, 14 Dec 2026); when the waiting places are taken too, or no place frees in time, it is answered 429 `rate_limited` with `Retry-After: 1`;
   - places go in turn: a request that has just arrived takes one only when none of its organization's requests is waiting, and a waiting one only when it has waited longest (one script in Valkey, so the look and the taking are one step);
   - a flood therefore holds at most 4 requests' worth of the database and 12 of the API's threads, and the other organizations keep the rest: a cell runs at least 2 API tasks of 12 threads, and the waiting places stay well under a cell's threads;
   - counted in Valkey (sorted sets of the requests in flight and waiting); a request that has run longer than 120 seconds no longer counts: its process died, or it is a question to the assistant, which point 1 limits;
   - when Valkey cannot be reached, requests go through;
   - set by OpenTofu for each cell (`org_in_flight`, 4; `org_waiting`, 8); 0 (off) in development and the tests.
3. **An organization prepares at most one export an hour** (`exports.EVERY`): within the hour after an export is ready, asking again is refused with 429 `export.too_soon`, and the ready one can be downloaded. A failed export does not count. Exports still run one at a time.
4. **The limits a minute stay as they are**: 1,200 per person and 6,000 per organization. They bound volume; the in-flight limit bounds cost. Atlas, 200 people at work in PT-1, sent about 2,200 requests a minute: a lower limit for the organization would refuse real work, and no count a minute would have stopped PT-4's costly requests.
5. **Every background task is imported while Django starts**, not only by Celery's discovery: the kernel's and the export's tasks are imported in their apps' `ready()`, and a test checks that a fresh process knows every task.

## Consequences

- One organization can no longer take the whole cell through the assistant, costly requests or exports; PT-4 measures it (PERFORMANCE_BASELINE).
- An organization's people may wait a moment when more than 4 of their requests are being served at once, and see "try again" when the assistant is answering three of their questions or the waiting places are full. PT-1 measures what Atlas's people see: 0.015% refused, within its 0.1%.
- An Owner who needs a second export within the hour waits for it.
- The in-flight limit costs a round trip to Valkey before and after each API request, and one every 10 ms while a request waits.
- A cell with fewer than 24 API threads needs fewer waiting places: on 12, a flood of costly requests holds them all.
- The value 4 was measured on this Mac, whose database has 4 processors. A cell's database is another size: the limit is checked with PT-4 when a cell is first sized (ADR-0043).
- A worker on a Mac builds exports and sends e-mail again.
