# Reliability, backup and disaster-recovery plan

This plan builds on NFR-REL-01 (99.9% availability; RPO ≤ 15 min; RTO ≤ 4 h), DATABASE_ARCHITECTURE §8 and TARGET_SYSTEM_ARCHITECTURE §8.

The figures are **targets** until verified by the R0 restore drill and the R1 load tests.

## 1. Service level objectives (per cell)

| SLI | SLO | Measurement |
| --- | --- | --- |
| Availability: staff app and API (successful responses excluding 4xx / all requests, plus synthetic login and read probes) | **99.9%** monthly (≈ 43 min of error budget) | Load-balancer logs + synthetic probes every minute from 2 locations |
| Availability: client portal | 99.9% | Same |
| API latency: reads | p95 < 300 ms | OpenTelemetry server spans |
| API latency: writes | p95 < 600 ms | Same |
| Dashboards (read models) | p95 < 1.5 s | Same |
| Job freshness: outbox relay | 99% of events published < 30 s | Outbox lag metric |
| E-invoice submission | 99% submitted to the provider < 5 min after issue (provider SLA permitting) | Submission timestamps |
| Metric syncs (R2) | 95% of connections synced within 26 h | Sync-run records |
| Restore capability | Quarterly drill meets RPO ≤ 15 min and RTO ≤ 4 h | Drill report |

**Error-budget policy:**

| Budget consumed in the month | Response |
| --- | --- |
| More than 50% | Feature releases for that cell need SRE sign-off |
| 100% | Feature freeze in that cell until reliability fixes ship (security fixes are exempt) |

Provider-caused incidents (e-invoicing, connectors, AI) are tracked separately with their own SLIs, so they don't hide our own defects.

## 2. Failure domains and resilience patterns

| Failure domain | Design |
| --- | --- |
| Single task or container | Stateless API and worker tasks; at least 2 API tasks in separate availability zones; health checks; auto-replacement |
| Availability zone | Multi-AZ database (synchronous standby); tasks spread across 3 zones; Valkey with a replica |
| Database instance | Managed failover (about 60–120 s). Clients retry idempotent requests; writes carry idempotency keys |
| Region | Cell restored from cross-region backups **within the permitted jurisdiction** (§5, scenario D) |
| Third-party provider | Timeouts on every outbound call (lint rule); **circuit breakers** per provider; queued retries with exponential backoff and jitter; dead-letter queues and alerts |
| Noisy tenant | Per-tenant rate limits, statement timeouts, job concurrency caps (MULTI_TENANCY §5) |
| Bad deploy | Canary per cell (10% → 100%) with automatic rollback on SLO burn; feature flags; expand → contract migrations |

**Graceful degradation** (the core keeps working):

| Dependency down | User impact | Behaviour |
| --- | --- | --- |
| AI provider | AI panel shows "unavailable" | No simulated answers; all workflows unaffected |
| E-invoicing provider | Invoices stay "issued, pending submission" | Queued; Finance alerted; nothing marked final |
| Connector partner | Results show "last synced …" and a staleness warning | No fabricated values |
| Email provider | Notifications in-app only | Email queued and retried; fallback provider |
| Job queue | Nothing people do fails | A job asked for while it is down waits in the outbox and is sent when it is back; e-mail is sent at once (ADR-0057) |
| Valkey | Higher latency; rate limits open until it is back (ADR-0052, ADR-0055) | The cache answers as an empty one: permissions are read from the database. Sessions are in PostgreSQL, so no logout storm (ADR-0057) |
| Object storage | Uploads and downloads fail with a clear error | Other features continue |

## 3. Capacity management

- Capacity reviews monthly per cell: database CPU, IOPS and storage growth; connection-pool use; queue depth; p95 trends.
- Headroom targets: database at most 60% CPU p95; storage alert at 70%.
- Autoscaling on API CPU and request rate; workers scale on queue depth.
- **Load test before R1 and before each new cell:** NFR-PERF targets with 1,000 synthetic tenants and the largest-tenant profile (150 staff, 3 years of data).

## 4. Backup matrix

| Data | Method | Frequency | Retention | Location | Encryption | Verified by |
| --- | --- | --- | --- | --- | --- | --- |
| PostgreSQL | Managed point-in-time recovery (WAL) | Continuous | 35 days (prod) | Same region, multi-AZ | KMS (cell key) | Quarterly PITR drill |
| PostgreSQL | Automated snapshots + **copy to a second region within the jurisdiction** | Daily | 35 days daily, 12 monthly | Second region (same legal area) | KMS (separate key in the destination) | Quarterly full restore |
| PostgreSQL | Logical export of each tenant (for single-tenant recovery and portability) | Weekly + on demand | 4 weekly | Backup bucket (write-once, Object Lock) | KMS | Monthly sample restore |
| S3 files | Versioning + cross-region replication within the jurisdiction | Continuous | Per tenant retention; non-current versions 30 days | Second region | SSE-KMS | Quarterly sample restore |
| Audit and security logs | Monthly partitions archived to write-once storage | Monthly | ≥ financial retention (default 10 years) | Archive bucket (Object Lock, compliance mode) | KMS | Annual integrity check |
| Secrets | Secrets Manager replication | Continuous | Version history | Second region | KMS | DR drill |
| Infrastructure | OpenTofu state (versioned, locked) + modules in Git | Per change | Git history | Separate account | KMS | DR drill rebuild |
| CI artefacts | Signed images in the registry, replicated | Per build | 90 days + release tags permanently | Second region | — | DR drill |

**Ransomware resilience:**

- Write-once (Object Lock) copies for the logical exports and audit archives.
- Backup administration is in a **separate AWS account**, with credentials different from production.
- Deletion of backups requires two people.

## 5. Disaster scenarios and runbooks

| # | Scenario | Detection | Response | RPO / RTO target |
| --- | --- | --- | --- | --- |
| A | Task or container crash | Health checks | Auto-replace | 0 / minutes |
| B | Availability-zone outage | AZ health, error rate | Automatic Multi-AZ failover; tasks rescheduled | ≈ 0 / < 5 min |
| C | **Data corruption or bad migration** | Reconciliation jobs, error spikes, user reports | Stop writes for the affected module (feature flag or maintenance mode) → PITR to a **parallel instance** at T-before → diff → repair forward with audited corrections, or cut over (expand/contract keeps the previous code compatible) | ≤ 15 min / ≤ 4 h |
| D | **Region loss** | Provider health, probes | Declare a disaster → restore the latest cross-region snapshot plus replicated files in the secondary region (same jurisdiction) → OpenTofu applies the cell → directory points tenants to the new endpoint → communicate | ≤ 24 h (snapshot) or ≤ 15 min if cross-region replicas are enabled (decided per cell at Gate 7) / ≤ 4–8 h |
| E | Credential compromise or ransomware | Security alerts, anomalous IAM | Incident runbook (SECURITY §10): revoke credentials, isolate the account, restore from write-once copies into a clean account, rotate all secrets, forensics | Per scenario C/D |
| F | Accidental tenant purge or mass delete | Audit and security events | Purge has a retention delay and a two-step confirmation. If it happens anyway: restore a copy → export the tenant → import as a new tenant → reconcile | ≤ 24 h / ≤ 8 h |
| G | Provider outage (AI, e-invoicing, connectors, email) | Circuit breaker open, SLI drop | Degrade gracefully (§2); communicate on the status page; drain the backlog after recovery | n/a |
| H | Key or KMS mistake (key scheduled for deletion) | AWS Config rule, alarms | Key deletion window 30 days; alarm on scheduled deletion; two-person rule | n/a |

**Region-loss note:** the RPO for region loss depends on whether a cross-region read replica runs per cell. That costs more but gives an RPO of minutes. **The decision is per cell at Gate 7**, constrained by the jurisdiction. For example, the Egypt cell may have **no** second in-country region, and then backups would have to stay in-country. That is an open item tied to the legal opinion.

## 6. Testing reliability

| Exercise | Frequency | Pass criteria |
| --- | --- | --- |
| PITR restore drill (scenario C) | Quarterly | Restored to a chosen minute; reconciliation checks pass (counts, money totals, FK integrity, row-level security active); measured RTO recorded |
| Full cell restore into a clean account (scenario D/E) | Twice a year | Cell serves traffic; isolation suite passes on the restored cell |
| Single-tenant recovery (scenario F) | Twice a year | The tenant is reconstructed with an exact reconciliation |
| Game day: provider outages and AZ failure | Quarterly | Degradation behaves as specified; alerts fire; runbooks followed |
| Load and fairness test | Before R1, before each cell, then quarterly | NFR-PERF met; no tenant starves another |

Every exercise produces a written report with action items, tracked to closure.

Until hosting is approved (ADR-0043), the PITR drill is `make restore-drill` on the Mac: a backup restored beside the original and reconciled with it (ADR-0056). It shows the recovery time and the reconciliation, not the 15-minute recovery point, which needs the cells' point-in-time recovery. Reports: [RESTORE_DRILLS](../quality/RESTORE_DRILLS.md).

## 7. Operations

- **On-call:** a 24/7 rotation (business-hours primary plus an escalation contact) from the pilot onwards. Alert routing by severity.
- **Incident levels:**

  | Level | Examples | Response |
  | --- | --- | --- |
  | SEV1 | Data exposure, multi-tenant outage, financial corruption | 15 min, all hands |
  | SEV2 | Single-feature outage, degraded SLO | 1 h |
  | SEV3 | Minor | Next business day |

  SEV1 and SEV2 get a blameless post-incident review within 5 business days.
- **Change management:**
  - Every production change goes through CI/CD (no console changes).
  - Migration review for destructive operations.
  - A release calendar avoids month-end close days, which are the agencies' invoicing peaks.
- **Status page:** per cell, with component status: app, portal, AI, e-invoicing, integrations.
- **Customer communication:**
  - Incident updates every 30 min during a SEV1.
  - Breach notification per the data processing agreement and the law (SECURITY §9–10).
