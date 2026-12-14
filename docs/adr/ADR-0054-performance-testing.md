# ADR-0054: Performance testing on the local stack

- **Status:** Accepted (13 Dec 2026). Proposed the same day with slice S1.13 part 3a; its decisions (S1.13 decisions 19 to 24) were confirmed by the user on 13 Dec 2026.
- **Rules:** TEST_STRATEGY §5 (PT-1 to PT-7); QUALITY_GATES G-REL-4; ACCEPTANCE_CRITERIA (performance); NFR-PERF.
- **Context documents:** ADR-0043 (local only), ADR-0052 (rate limits and statement timeouts), [PERFORMANCE_BASELINE](../quality/PERFORMANCE_BASELINE.md).

## Context

The pilot's exit criteria include PT-1 to PT-6 and a baseline for G-REL-4. There was no load tool, no dataset of an agency's size, and no staging: since 8 Dec 2026 everything runs on one Mac with 8 GB of memory.

## Decision

1. **k6 2.4.0, in its container** (free), with the scenarios in `tools/perf`. A scenario's targets are its thresholds, so a run fails when one is missed or more than 0.1% of requests fail.
2. **One large agency, built in about a minute** (`make perf-seed`, in its own database `northstar_perf`):
   - Atlas Agency: 150 staff in every role, 80 clients and 120 agreements, three years of projects, tasks, timesheets, time, invoices, payments, expenses and bookings;
   - the people, teams, catalogue, clients and agreements go through the application, as the browser tests' seed does;
   - the history is inserted in bulk, marked billed the way an invoice run marks it, so a run today bills only what is due now;
   - a seeded random generator makes every build the same.
3. **The API runs as a cell runs it:**
   - gunicorn with 3 workers of 4 threads and `DEBUG` off;
   - through PgBouncer;
   - with ADR-0052's statement timeouts and rate limits (`make perf-api`).
4. **Load users sign in through the real API.** allauth's limit of 30 sign-ins a minute from one address is kept, so they sign in at most 29 a minute. Their sessions are saved and reused while they last (`tools/perf/signin.py`).
5. **Each virtual user is a real person of the agency and opens only what their navigation shows:**
   - their permissions are read from `/api/v1/me` at sign-in;
   - staff log time and follow their tasks;
   - managers follow the projects they run;
   - account managers their clients, finance its invoices, and leaders the dashboards.
6. **Results are this machine's baseline.** They are judged against the targets and kept in PERFORMANCE_BASELINE for G-REL-4. The database, the API and the load generator share one laptop. "Met on staging at production size" waits for hosting.

## Consequences

- PT-1 and PT-5 can be rerun in minutes on any change (`make perf`), and the next run has a baseline to compare against.
- A run that slows a page by more than 10% is visible against the table; the automated comparison comes with part 3c.
- The numbers do not predict a hosted cell's: they come from a laptop where one process's load slows the others.

## Addendum: part 3b (13 Dec 2026; S1.13 decisions 25 to 31, confirmed by the user on 13 Dec 2026)

7. **The scenarios' small agencies are built beside Atlas** in the same database: 20 billing studios for PT-2 and 300 team studios for PT-3 (`devtools/perf_tenants.py`).
8. **Thousands of load users are signed in within the process** (`make perf-sessions`), with the real session and organization code and without the password check. Only staff without two-factor are signed in this way; the people with it still sign in through the API (point 4).
9. **A scenario may run faster than the plan's peak**, never slower: PT-3 submits at four times the plan's rate.
10. **Targets that need a missing integration are reported as not measurable**, with what could be checked instead: PT-2's e-invoice queue drain waits for an e-invoicing provider; every issued invoice is checked for its submission.

## Addendum: part 3c (14 Dec 2026, proposed; S1.13 decisions 37 to 39 wait for the user's confirmation)

11. **PT-4 runs 1,000 organizations in one database**: Atlas, the 320 studios of PT-2 and PT-3, and 679 quiet studios of 3 people. One person of each of the 999 small ones works throughout while Atlas floods the assistant and the export, then sends costly requests above its limit. The perf API and worker use their own queues (`ns-perf-`), and the assistant is answered by the rehearsal model with a set time a reply: no model is loaded on the Mac, and no question leaves it.
12. **G-REL-4 is checked by `tools/perf/check.py`** after every `make perf`: each request group's p95 against [performance-baseline.json](../quality/performance-baseline.json). A group fails when it is more than 10% and more than 10 ms slower: 10% of a 20 ms read is noise. A run becomes the baseline only when recorded (`make perf-check RECORD=1`), after its results are accepted. On this laptop the tail also moves with the machine's state: on 14 Dec 2026, with memory swapped out, PT-1 on unchanged code and with no fairness limit had a read p95 of 130 ms, against 60 ms on 13 Dec, while the medians were the same. So a failed comparison is repeated on the previous release's code the same day before it counts as a regression.
13. **PT-4 runs on an API sized as a cell's smallest**: two tasks of 12 threads (`make perf-api WORKERS=6`). The other scenarios run on one task's 12 threads, as before. A waiting request holds a thread, so the fairness limits are measured on the threads a cell has.

