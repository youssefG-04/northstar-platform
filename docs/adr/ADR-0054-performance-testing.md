# ADR-0054: Performance testing on the local stack

- **Status:** Proposed (13 Dec 2026, with slice S1.13 part 3a, under the continuous-execution mode the user set on 3 Dec 2026). Its decisions (S1.13 decisions 19 to 24) wait for the user's confirmation.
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
