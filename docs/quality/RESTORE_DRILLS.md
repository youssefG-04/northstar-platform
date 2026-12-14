# Restore drills

The written record of each restore drill (G-REL-5; RELIABILITY_AND_DR_PLAN §6). Until hosting is approved the drill runs on this Mac with `make restore-drill` ([ADR-0056](../adr/ADR-0056-local-restore-drill.md)); the cloud drill is DEPLOYMENT_RUNBOOK §8.

| Target | Result |
| --- | --- |
| RTO ≤ 4 h | Measured each drill: the restore and its checks |
| RPO ≤ 15 min | Not shown on the Mac: a local backup is a moment (`pg_dump`), so the recovery point is the last backup. Shown by the first cloud drill, with point-in-time recovery |
| Reconciliation | Every table's rows (count and content checksum), the schema, row-level security and every policy, the app role's grants: the same in the copy as in the original |
| Isolation on the copy | The app role sees one organization's rows only, and nothing without one |
| Files | Every file the copy needs is in the backup, matching its checksum; any the store lacks is put back |

## 14 Dec 2026: `northstar_perf` (S1.13 part 4)

The perf dataset: 1,000 organizations (Atlas Agency's three years, 320 studios, 679 quiet ones), 130 tables, 1,135,175 rows; 83 export archives ready to download (486 MB). MacBook Pro on mains power, Low Power Mode off.

| Step | Time |
| --- | --- |
| Database backup (35 MB) | 3.1 s |
| Files backup (83 files, 486 MB) | 5.3 s |
| Restore into `northstar_perf_restore` | 9.2 s |
| Reconciliation with the original | 2.7 s |
| Isolation as the app role | 0.4 s |
| Files checked; put back where missing | 0.6 s (none missing) |
| **Recovery: restore and checks** | **12.8 s**, against 4 h |

**Passed.** No difference in any table's rows, in the schema, in row-level security (119 policies) or in the grants. For the two largest organizations, the app role saw their own 230,651 rows across 118 tables and no other organization's, and nothing without an organization.

What the first runs found, both fixed in the drill and not in the data:

- PostgreSQL printed 11 constraints and 4 indexes differently after the restore (the same expression with casts placed elsewhere); definitions are now compared without casts and brackets.
- The app role may not read the outbox (it only writes there; the relay reads it as another role), so the isolation check skips tables the app role cannot read.

Next drill: before the R1 release, and by 31 Mar 2027 at the latest.
