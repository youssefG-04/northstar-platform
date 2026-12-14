# Performance baseline

The results of the performance scenarios of [TEST_STRATEGY](TEST_STRATEGY.md) §5, kept as the baseline that G-REL-4 compares against: a release may not make any p95 more than 10% slower. Started with S1.13 part 3a on 13 Dec 2026 ([ADR-0054](../adr/ADR-0054-performance-testing.md)).

## Where the numbers come from

Since 8 Dec 2026 Northstar runs only on this Mac (ADR-0043). Every run here is local:

| Part | What |
| --- | --- |
| Machine | MacBook Pro, 8 cores, 8 GB of memory, Low Power Mode off: on mains power for PT-1, PT-5 and PT-4, on battery (above 90%) for PT-3 and PT-6 |
| Docker | 4 cores and 4 GB: PostgreSQL 17, PgBouncer and Valkey (`make up`), and other projects' containers |
| API | gunicorn as a cell's task runs it: 3 workers of 4 threads (for PT-4, 6 workers: a cell's two tasks), `DEBUG` off, through PgBouncer, with the statement timeouts and rate limits of ADR-0052 and, from PT-4 on, the fairness limits of ADR-0055 (`make perf-api`); the worker as a cell runs it, 4 at once (`make perf-worker`); the assistant answered by the rehearsal model, 2 seconds a reply |
| Load | k6 2.4.0 in its container, on the same Mac (`make perf`) |
| Data | `make perf-seed`, in about 7.5 minutes. **Atlas Agency:** 150 staff, 80 clients, 120 agreements, 370 projects, about 8,100 tasks, 12,100 timesheets, 137,000 time entries and 1,200 issued invoices over three years (the history ends on the day of the build, so the counts move a little). **20 billing studios** (PT-2): 7 people, 40 clients and 200 agreements each, all due this month, e-invoicing on. **300 team studios** (PT-3): 20 people each, last week filled in and not submitted. **679 quiet studios** (PT-4): 3 people each, making 1,000 organizations; about 10.5 minutes in all |

The database, the API and the load generator share one laptop, so these numbers are this machine's. They show the targets are met at the sizes of the scenarios, and they are the baseline for later runs on the same machine. The acceptance criterion "PT-1..PT-6 targets met on staging at production size" needs a hosted environment, which is not approved (ADR-0043).

## Results

### PT-1: interactive mix (13 Dec 2026)

200 virtual users, each one of Atlas's people working as their role does, one page every 3 to 8 seconds, held 30 minutes after a two-minute ramp. 72,919 requests (37 a second), **none failed**.

| Kind | Target p95 | p95 | Median | p99 |
| --- | --- | --- | --- | --- |
| Reads | < 300 ms | **59 ms** | 24 ms | 125 ms |
| Writes | < 600 ms | **83 ms** | 47 ms | 140 ms |
| Dashboards | < 1.5 s | **141 ms** | 56 ms | 201 ms |

By page, p95: invoices list 227 ms, home 147 ms, timesheets 138 ms, log time 84 ms, utilization 85 ms, time week 65 ms; every other page under 55 ms.

**With the fairness limits (14 Dec 2026).** PT-1 again, held 10 minutes, with ADR-0055's limits (4 of Atlas's requests served at once and 8 waiting, in turn): 26,177 requests, 4 failed (0.015%; 3 refused because the waiting places were taken). The same day, the same run with no limit:

| Kind | p95 with the limits | p95 with no limit, the same day | p95 on 13 Dec (the baseline) |
| --- | --- | --- | --- |
| Reads | **85 ms** | 130 ms | 59 ms |
| Writes | **117 ms** | 197 ms | 83 ms |
| Dashboards | **148 ms** | 221 ms | 141 ms |

The medians were the same as on 13 Dec (reads 28 ms): the Mac was slower in the tail that day, with its memory swapped out, and the limits made Atlas quicker, not slower, because its own requests no longer crowd the database's 4 processors. The 13 Dec run stays the baseline. Before the requests were served in turn, 4 waiting places refused 0.73% of these requests (a request that had just arrived could take a place freed while others waited); 8 waiting places without the turn refused 0.023% but let a waiting request wait up to 2 s (reads p95 577 ms).

### PT-5: large-tenant analytics (13 Dec 2026)

30 virtual users (leaders, managers, finance) opening every home view and the reports with little pause, over a quarter or a year (the most the homes and utilization allow), and profitability also over three years; 5 minutes. 9,025 requests (26 a second), **none failed**.

| Measure | Target | Result |
| --- | --- | --- |
| Dashboards p95 | < 1.5 s | **173 ms** (home 212 ms, utilization 146 ms, profitability 82 ms, burn 63 ms) |
| Nightly reconciliation of the large tenant | < 15 min | **4.0 s**, no drift (`make perf-job JOB=reconcile`) |

PT-1 and PT-5 ran with Atlas alone in the database, before the studios were added (part 3b). Atlas's own data did not change; part 3c's fairness run measures with every tenant.

### PT-2: month-end invoice runs (13 Dec 2026)

The 20 billing studios at once: each studio's finance manager starts the month's run for its legal entity (200 agreements: monthly retainer fees, fixed-fee instalments and last week's approved hours), then issues every draft, four at a time. E-invoicing is on, so every issue also creates its e-invoice submission. 4,020 requests, **none failed**.

| Measure | Target | Result |
| --- | --- | --- |
| Each run (one request creates the 200 drafts) | < 60 s | **2.6 s** at most (median 1.6 s) |
| Drafts | one per agreement | **4,000** of 4,000 |
| Numbering (N-5) | no gap | **No gap or duplicate** in any entity's series (`make perf-job JOB=numbering`) |
| E-invoice submissions | one per issued invoice | **4,000** of 4,000, created as each invoice was issued |
| E-invoice queue drains within its SLA | | **Not measurable**: no e-invoicing provider is connected (the ETA integration waits on a provider), so nothing drains the queue |

Issuing is listed, not judged: with 80 issues in flight on the API's 12 threads, an issue answers in 589 ms median (p95 1,034 ms), about 85 a second in all, and each studio issued its 200 invoices in 45 s.

### PT-3: Monday timesheet peak (13 Dec 2026)

The 300 team studios' 5,700 staff: 90% of them (5,130) open last week and submit it. The plan's peak is 90% within two hours; here they arrive **four times as fast**, 3 a second for 28.5 minutes. 10,260 requests, **none failed**; 5,130 timesheets submitted, 570 left open.

| Measure | Target | Result |
| --- | --- | --- |
| Reads p95 (the week) | < 600 ms | **109 ms** (median 88 ms, p99 154 ms) |
| Writes p95 (submit) | < 600 ms | **102 ms** (median 82 ms, p99 123 ms) |
| Lock contention (409 or 5xx) | none | **0** |

### PT-6: organization export (13 Dec 2026)

| Measure | Target | Result |
| --- | --- | --- |
| Atlas's export (150 people, more than the 100 of the scenario): asked by the Owner, built as the worker builds it | < 15 min (NFR-PERF-04) | **11.9 s**: 114 tables, 199,598 rows, a 5.7 MB archive (`make perf-job JOB=export`) |

Atlas has no stored files. The export with files was measured in S1.12 part 5d: 100 people, a year of activity and 300 files of 1 MB in 19.5 s (a 323 MB archive).

### PT-4: fairness across 1,000 organizations (14 Dec 2026)

One person of each of the 999 small organizations works throughout, 20 pages a second in all (their week, their tasks, notifications, home). Three phases of 6 minutes:

- **quiet:** only the others;
- **flood:** Atlas floods the assistant (30 of its people ask again as soon as they are answered, each answer taking the model 4 seconds) and its Owner asks for the export every few seconds;
- **limit:** Atlas's people open their home 110 times a second, above their organization's 6,000 a minute (the rate-limit review).

The API runs as a cell's two smallest tasks, 24 threads (`make perf-api WORKERS=6`), with ADR-0055's limits. 70,900 requests; none of the others' 21,584 failed.

| Measure | Target | Result |
| --- | --- | --- |
| The others' p95 during the flood | within 10% of before | **74 ms**, against 90 ms before (`tools/perf/check.py`) |
| The assistant's limits | engage | 3 questions answered at once: **7,037** refused `ai.busy` at once; **202** answered until the monthly cap of 200 (two in flight as it was reached), then **2,427** refused `ai.over_cap` |
| Exports | one at a time | **1** built; **112** refused `export.too_soon` (one an hour); never two open |
| The others' reads | p95 < 300 ms | **90 ms** quiet, **74 ms** flood |
| The others during the limit phase | recorded | p95 **1.1 s** (median 204 ms); **28,075** of Atlas's requests refused 429, nearly all because 4 were served and 8 waited |

How the limits were chosen (ADR-0055), the others' p95 while Atlas opened its home 110 times a second:

| Requests an organization may have served at once | API threads | The others' p95 |
| --- | --- | --- |
| no limit (13 Dec, PT-4's first run) | 12 | **37 s**; Atlas never reached its 6,000 a minute |
| 8, refused beyond | 12 | 8.2 s |
| 4, refused beyond (2-minute phases) | 12 | 176 ms |
| 2, refused beyond (2-minute phases) | 12 | 120 ms |
| 4, and 4 waiting up to 2 s | 12 | 1.3 s; but 0.73% of Atlas's PT-1 requests refused |
| 4, and 8 waiting, in turn | 12 | 2.6 s: Atlas's 12 requests hold every thread |
| 4, and 8 waiting, in turn (2-minute phases) | 24 | 256 ms |
| **4, and 8 waiting, in turn** (chosen) | 24 | **1.1 s** (median 204 ms); 0.015% of Atlas's PT-1 requests refused |

Waiting lets Atlas's busy moments through instead of refusing them, at the cost of the waiting requests' threads during a flood: on 12 threads the waiting places would take them all, so a cell runs at least two tasks. Two-minute phases flattered the limits; the 6-minute phases are what is recorded. Back-to-back exports, before they were spaced an hour apart, took the others' p95 from 242 ms to 921 ms.

PT-7 (soak) is not in S1.13.

## Watch items

- **The invoice and timesheet lists are not paginated.** At 1,199 invoices the list's p95 is 227 ms, the slowest read, and it grows with every invoice. It is within the target for years at Atlas's pace (about 33 invoices a month), but it is the first read to page when a larger agency is onboarded.

## How to run

```bash
make up                                  # the local services
make perf-seed                           # the dataset (about 7.5 minutes; stop perf-api first, it holds the database)
make perf-api                            # in its own terminal
make perf-sessions                       # PT-3's 5,700 sessions, opened in-process (about 3 minutes)
make perf                                # PT-1 (VUS=200 HOLD=30m); people sign in once, at most 29 a minute
make perf PT=pt5-analytics               # PT-5 dashboards
make perf-job JOB=reconcile              # PT-5 reconciliation
make perf PT=pt2-invoice-runs            # PT-2, then:
make perf-job JOB=numbering              # PT-2's numbering and e-invoice check
make perf PT=pt3-timesheets              # PT-3 (RATE=3 a second, about 28.5 minutes)
make perf-job JOB=export                 # PT-6
make perf-worker                         # in its own terminal, for PT-4's exports
make perf PT=pt4-fairness                # PT-4, against `make perf-api WORKERS=6` (PHASE_MINUTES=6: about 19 minutes)
make perf-check PT=pt1-interactive       # G-REL-4 again for the newest run; RECORD=1 makes it the baseline
```

PT-2 and PT-3 change the data (invoices issued, weeks submitted): rebuild with `make perf-seed` before running them again.

Each run's full summary is written to `.local/perf`. A run fails when a target is missed or more than 0.1% of requests fail.

**G-REL-4.** `make perf` ends with `tools/perf/check.py`, which compares the run's p95 of every request group with [performance-baseline.json](performance-baseline.json): a group fails when it is more than 10% **and** more than 10 ms slower (10% of a 20 ms read is noise). For PT-4 it also gives the fairness verdict. The baseline holds the runs of this page; a run becomes the baseline with `make perf-check PT=... RECORD=1`, when its results are accepted. The tail also moves with the Mac's state (PT-1 with the fairness limits, above): repeat a failed comparison on the previous release's code the same day before calling it a regression.

Before PT-4, Atlas's AI usage and the time of its last export decide what the run can show: a rebuilt dataset starts with neither. To run PT-4 again on the same dataset, clear them first (the perf database only):

```bash
docker exec northstar-local-postgres-1 psql -U postgres -d northstar_perf -c "delete from ai_usage; update lifecycle_export set finished_at = finished_at - interval '2 hours', requested_at = requested_at - interval '2 hours' where finished_at > now() - interval '2 hours';"
```

The small studios' sessions expire: open them again with `make perf-sessions` when the others' requests answer 401.
