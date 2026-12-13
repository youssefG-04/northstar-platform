# Performance baseline

The results of the performance scenarios of [TEST_STRATEGY](TEST_STRATEGY.md) §5, kept as the baseline that G-REL-4 compares against: a release may not make any p95 more than 10% slower. Started with S1.13 part 3a on 13 Dec 2026 ([ADR-0054](../adr/ADR-0054-performance-testing.md)).

## Where the numbers come from

Since 8 Dec 2026 Northstar runs only on this Mac (ADR-0043). Every run here is local:

| Part | What |
| --- | --- |
| Machine | MacBook Pro, 8 cores, 8 GB of memory, on mains power with Low Power Mode off |
| Docker | 4 cores and 4 GB: PostgreSQL 17, PgBouncer and Valkey (`make up`), and other projects' containers |
| API | gunicorn as a cell runs it: 3 workers of 4 threads, `DEBUG` off, through PgBouncer, with the statement timeouts and rate limits of ADR-0052 (`make perf-api`) |
| Load | k6 2.4.0 in its container, on the same Mac (`make perf`) |
| Data | Atlas Agency (`make perf-seed`): 150 staff, 80 clients, 120 agreements, 370 projects, 8,143 tasks, 12,113 timesheets, 136,948 time entries and 1,199 issued invoices over three years |

The database, the API and the load generator share one laptop, so these numbers are this machine's. They show the targets are met at the agency size of PT-1 and PT-5, and they are the baseline for later runs on the same machine. The acceptance criterion "PT-1..PT-6 targets met on staging at production size" needs a hosted environment, which is not approved (ADR-0043).

## Results

### PT-1: interactive mix (13 Dec 2026)

200 virtual users, each one of Atlas's people working as their role does, one page every 3 to 8 seconds, held 30 minutes after a two-minute ramp. 72,919 requests (37 a second), **none failed**.

| Kind | Target p95 | p95 | Median | p99 |
| --- | --- | --- | --- | --- |
| Reads | < 300 ms | **59 ms** | 24 ms | 125 ms |
| Writes | < 600 ms | **83 ms** | 47 ms | 140 ms |
| Dashboards | < 1.5 s | **141 ms** | 56 ms | 201 ms |

By page, p95: invoices list 227 ms, home 147 ms, timesheets 138 ms, log time 84 ms, utilization 85 ms, time week 65 ms; every other page under 55 ms.

### PT-5: large-tenant analytics (13 Dec 2026)

30 virtual users (leaders, managers, finance) opening every home view and the reports with little pause, over a quarter or a year (the most the homes and utilization allow), and profitability also over three years; 5 minutes. 9,025 requests (26 a second), **none failed**.

| Measure | Target | Result |
| --- | --- | --- |
| Dashboards p95 | < 1.5 s | **173 ms** (home 212 ms, utilization 146 ms, profitability 82 ms, burn 63 ms) |
| Nightly reconciliation of the large tenant | < 15 min | **4.0 s**, no drift (`make perf-job JOB=reconcile`) |

### Not yet measured

PT-2 (month-end invoice runs), PT-3 (Monday timesheets) and PT-6 (export) come with S1.13 part 3b; PT-4 (fairness) with part 3c. PT-7 (soak) is not in S1.13.

## Watch items

- **The invoice and timesheet lists are not paginated.** At 1,199 invoices the list's p95 is 227 ms, the slowest read, and it grows with every invoice. It is within the target for years at Atlas's pace (about 33 invoices a month), but it is the first read to page when a larger agency is onboarded.

## How to run

```bash
make up                                  # the local services
make perf-seed                           # the dataset (about a minute; stop perf-api first, it holds the database)
make perf-api                            # in its own terminal
make perf                                # PT-1 (VUS=200 HOLD=30m); people sign in once, at most 29 a minute
make perf PT=pt5-analytics               # PT-5 dashboards
make perf-job JOB=reconcile              # PT-5 reconciliation
```

Each run's full summary is written to `.local/perf`. A run fails when a target is missed or more than 0.1% of requests fail.
