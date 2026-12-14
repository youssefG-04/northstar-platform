# Pilot rehearsal, 14 Dec 2026: the legacy demo company

`make pilot-rehearsal` (S1.13 part 5a) ran MIGRATION_STRATEGY §7 on this Mac, from the legacy company's database to its people signed in: the freeze copy, the dry run (profile, transform, validate), the final run into a fresh database, and every role's first sign-in. The legacy demo company stands in for a pilot agency until one is chosen. No personal details are in this record.

**Passed in 25.5 s**, from the freeze copy to the last role signed in. MacBook Pro, Low Power Mode off.

| Step | Time | Result |
| --- | --- | --- |
| Freeze copy: hash the legacy database and its write-ahead log, copy them byte for byte | 0.0 s | SQLite never opens the original; both hashes were the same at the end |
| Profile | 1.6 s | |
| Transform into the interchange | 0.6 s | |
| Validate | 0.6 s | **25 of 25 checks passed** |
| A fresh database, created and migrated | 16.2 s | At a real cutover the database exists already |
| Import into a new organization, with its reconciliation | 1.5 s | **17 of 17 reconciliation items passed**; 7,513 records kept aside; 86 review items |
| The first sign-in of one person of each role | 5.0 s | 11 roles, all signed in and opened their pages |

## What was loaded

50 people (49 with a profile) in 30 units, their pay and leave; 12 companies, 12 contacts, 12 leads, 14 opportunities, 10 proposals, 10 agreements with 20 billing schedule items; 10 projects with 88 members, 30 milestones, 70 tasks, 10 deliverables and 10 campaigns; 7 timesheets; 10 payments. The legacy company has no invoices. Each figure is reconciled in [import-northstar-demo-company.md](import-northstar-demo-company.md) (12 Dec 2026), which this run matched item for item.

## The first sign-in

One person of each role, through the API as the apps call it: "Forgot password", a password of their own, the address confirmed from the e-mail (no address is taken as verified, and no legacy password is carried over: ADR-0051), then two-factor enrolment after confirming the password, for the roles that require it.

| Role | Two-factor | What they opened (records shown) |
| --- | --- | --- |
| Owner | enrolled | people (50), companies (12), agreements (10), projects (10), payments (10) |
| Agency Admin | enrolled | people (50), companies (12) |
| HR Manager | enrolled | people (50) |
| Executive | not required | people (50), companies (12), agreements (10), projects (10), payments (10) |
| Finance Staff | not required | companies (12), agreements (10), payments (10) |
| Sales Manager | not required | people (5), companies (7), agreements (5) |
| Sales Representative | not required | companies (3), agreements (2), their week |
| Project Manager | not required | their tasks (5), people (28), companies (7), agreements (7), projects (7), their week |
| Department Head | not required | people (23), projects (10), their week |
| Team Lead | not required | people (5), their week |
| Team Member | not required | their tasks (2), projects (2), their week |

Every role read its home, notifications and leave balances. What each role may not open (the Owner's week, a sales representative's people) answered 403, as USER_ROLES_AND_PERMISSIONS sets out.

## What the rehearsal found

- **The plan's seats.** The company has 50 current people and the plan 25: the import refuses until it is given the seats (`--seats`). A pilot agency's subscription is set before its final run.
- **The original's files.** The toolkit's copy through a read-only SQLite connection, used until now, leaves the database untouched but updates the time of its shared-memory file (`-shm`). The rehearsal and the toolkit's README now copy the files byte for byte and open only the copy.
- **Not rehearsed:** the review sign-off (the agency's: 86 items, step 2), the freeze of the legacy app (step 3) and the parallel run (step 6).
