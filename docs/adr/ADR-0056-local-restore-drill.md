# ADR-0056: The restore drill on this Mac

- **Status:** Accepted (14 Dec 2026, with slice S1.13 part 4). Its decisions are S1.13 decisions 40 to 44, confirmed by the user on 14 Dec 2026.
- **Rules:** QUALITY_GATES G-REL-5 (a restore drill passed within the quarter); RELIABILITY_AND_DR_PLAN §4 (backups) and §6 (the PITR drill: restored to a point, reconciliation passes, row-level security active, recovery time recorded); NFR-REL-01 (RPO ≤ 15 min, RTO ≤ 4 h).
- **Context documents:** ADR-0043 (local first: "restore drill" becomes a `make db-restore` drill on the Mac), ADR-0042 and DEPLOYMENT_RUNBOOK §8 (the cloud restore, to a new instance), ADR-0048 (exports), ADR-0009 (files).

## Context

Northstar runs on this Mac until hosting is approved. The database is backed up with `make db-backup` (`pg_dump`) and put back with `make db-restore`; the files people upload and the organizations' exports live in the local S3 store (SeaweedFS), which no backup covered. A drill had restored the demo database once, by hand (S0.2), and checked a few things by eye.

RELIABILITY_AND_DR_PLAN asks more of a drill: the copy reconciled with the original (counts, money, integrity, row-level security), and the recovery time recorded. A drill that restores over the original would also destroy the evidence it compares against.

## Decision

1. **`make restore-drill` restores beside the original, never over it** (`devtools/drill.py`, the `restore_drill` command). It backs the database up as `make db-backup` does, restores the backup into `<name>_restore`, compares the two, and removes the copy and the backup afterwards (`KEEP=1` keeps them). It refuses to drill a database whose name ends in `_restore`.
2. **The copy must match the original in everything a restore can lose:**
   - every table's rows, by count and by a checksum of every row's content (so money, dates and states are all compared, not only totals);
   - the schema: constraints (each still validated), indexes, functions, triggers, sequences' positions, owners, extensions;
   - row-level security: each table's enabled and forced flags, and every policy;
   - the app role's grants, its use of the schema, and the default privileges new tables get.

   PostgreSQL prints a constraint or index again from its parsed form, and a restore can place the casts and brackets differently for the same expression, so definitions are compared without them.
3. **The app role is then checked on the copy**: for the two largest organizations, on every table under row-level security it may read, it sees that organization's rows and no other's, and without an organization it sees nothing.
4. **The files the database needs are backed up too**: the files available to people and the exports ready to download, copied to disk with a manifest of sizes and SHA-256 checksums. The drill checks that every file the restored database needs is in the backup and matches its manifest and the checksum the database recorded, then puts back any the store is missing or holds at another size. The copies are not uploaded into a second bucket: the local store has 50 volume slots, and a second copy of the exports would take about ten of them.
5. **Recovery time is the restore and its checks**; the drill records it with each step's time in `.local/drills`, and [RESTORE_DRILLS](../quality/RESTORE_DRILLS.md) keeps the written record. It runs on `northstar_perf`, the largest local database (1,000 organizations), each quarter and before each release.
6. **On this Mac, the recovery point is the last backup.** `pg_dump` copies a moment; RPO ≤ 15 minutes needs point-in-time recovery (WAL archiving), which RDS gives a cell (DEPLOYMENT_RUNBOOK §8). The Mac does not archive WAL: nobody outside this Mac uses Northstar yet, and archiving would add a service to the local stack for no user. The cloud drill, with its point in time, runs when hosting is approved.

## Consequences

- G-REL-5 has a repeatable drill with a pass or fail verdict and a recorded recovery time, on the local stack.
- RPO ≤ 15 minutes is not shown on the Mac; it is shown by the first cloud drill.
- A copy of the database and of the files sits on the Mac's disk while the drill runs (about 0.5 GB for `northstar_perf`); the drill removes it.
- The checks (`devtools.drill`) work on any two PostgreSQL databases, so the cloud drill can reuse them against a restored instance.
