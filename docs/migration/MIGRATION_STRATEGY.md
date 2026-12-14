# Data migration and legacy replacement strategy — Phase Nine

**Scope:**

- The legacy **Northstar** SQLite databases in this repository: `data/hr.sqlite3` (schema v15, the working database) and `data/northstar-demo-company.sqlite3` (schema v11, the 50-employee demo).
- **Not in scope until confirmed:** the Odoo-based project whose Docker images exist on this machine (`smart-agency-erp/odoo-ai:20.0`, `odoo:20.0`, `hr-platform2-*`). This question has been open since Gate 5. If it holds real data, it needs its own inspection, mapping and migration plan, using the same toolkit pattern.

**Companion documents:**

- [ENTITY_AND_FIELD_MAPPING.md](ENTITY_AND_FIELD_MAPPING.md)
- [DATA_QUALITY_REPORT.md](DATA_QUALITY_REPORT.md)
- [tools/](tools/) — profile, transform and validate scripts
- [reports/](reports/) — reconciliation reports and manifests from the test runs

## 1. Principles

1. **The original is never written to.** Tools open sources read-only (`mode=ro`) and operate on **copies** made with SQLite's online backup API. Originals are hashed before extraction.
2. **The migration tool never executes legacy application code.** Running legacy start-up code would inject one agency's reference data and rewrite team leaders (Gate 1 TD-01).
3. **Every row has a declared fate:** migrated, archived (read-only history) or excluded (with a reason). Validation fails on any unlisted table or unaccounted row. Nothing is silently dropped. Rows that cannot be transformed go to a rejects file with a reason.
4. **Deterministic and re-runnable.** New IDs are deterministic UUIDv7: the timestamp comes from the record date and the rest from a hash of the legacy identity. Re-runs produce byte-identical output (verified), so loads are idempotent and reconcilable.
5. **Human confirmation before production load.** Inferred or missing information goes to a review queue that the agency Owner and Finance sign off.
6. **Load into a new tenant only.** A migration never mutates an existing tenant, so rollback means discarding that tenant.

## 2. What the inspection found (details: DATA_QUALITY_REPORT)

| Finding | Evidence | Consequence |
| --- | --- | --- |
| **No real business data in this repository** | Gate 1, re-verified: all accounts `@demo.local`; all 62 accounts in both databases use the **published demo password** | The pipeline is proven on demo data. A real customer migration repeats it on the customer's copy |
| Structural integrity is good | `integrity_check` ok; 0 foreign-key violations; 0 invalid dates or JSON; 0 orphaned soft references | Few rejects expected |
| One real data defect | 8 demo employees have `"Sales"` twice in their skills list | Caught by validation (duplicate IDs). Fixed by de-duplicating, plus a review item. The profiler now detects repeated list values |
| Information that does not exist in legacy | Agreement type; tax registration; e-invoicing profile; Arabic names; service units and effort templates; tax on invoices | Inferred values are flagged and missing ones requested in the review queue (53 items in the demo, 9 in `hr`) |
| Attachments | Neither database references any file. The 76 files under `data/uploads` and `data/business-uploads` are **unreferenced leftovers from test runs** | Not migrated. Recommend deleting them as runtime clutter (`data/` is git-ignored) |
| **Source drift while the legacy app runs** | `data/hr.sqlite3` changed after the copy: the legacy server running on port 8000 (since 29 Nov 22:25) wrote one `automation_runs` row from its hourly scheduler | The cutover requires **freezing the legacy app** before the final extraction (§5) |

## 3. Approach

```mermaid
flowchart LR
  A[(Legacy SQLite<br/>original)] -- "hash, then online backup (read-only)" --> B[(Copy)]
  B --> P[profile_legacy.py<br/>inventory, duplicates, invalid data, users, files]
  B --> T[transform.py<br/>entities + archive + external IDs + rejects + review]
  T --> V[validate.py<br/>accounting, integrity, reconciliation, determinism]
  V -->|"all PASS + review signed off"| L[Importer FR-MIG-01<br/>loads into a NEW tenant under row-level security]
  L --> R[Post-load reconciliation<br/>same checks against the database]
```

The **interchange format** (versioned, `format_version 1.0`) decouples extraction from the new platform's schema:

- one NDJSON file per target entity;
- archives per legacy table, tagged `restricted` or `internal`;
- `external_ids.ndjson`, which maps each (legacy table, ID) to the new UUID and is kept with the organization on load (`migration_externalid`);
- `rejects.ndjson`, `review.ndjson`, and a manifest with SHA-256 hashes.

The R1 importer (FR-MIG-01, ADR-0051: `manage.py import_legacy`) checks every file against the manifest and the validator's 25/25 first. It loads a new organization in one transaction, under row-level security, through a legacy loader in each owning context (records keep their history and their interchange ids), and audits the import. It keeps aside, as they were, the records it does not load yet and every archive (restricted ones encrypted), then re-runs the reconciliation against the database; any difference rolls the whole import back. Since S1.12 part 5a it loads the organization and its people, since part 5b the CRM and commercial records (billing schedules wait for the invoices), since part 5c delivery and time, and since part 5d invoices, payments and their allocations and billing schedules (settled against imported invoices; project costs stay aside until vendor bills, R2). `--report <file>.md` writes the final reconciliation report, with no personal details; the legacy demo company's is [reports/import-northstar-demo-company.md](reports/import-northstar-demo-company.md).

## 4. Test results (executed 30 Nov 2026, on isolated copies)

| Run | Source rows | Entity records | Archived rows | Rejects | Review items | Validation |
| --- | --- | --- | --- | --- | --- | --- |
| `hr.sqlite3` (v15) | 794 in 112 tables | 411 | 344 | 0 | 9 | **25/25 checks passed** |
| Demo company (v11) | 8,193 in 95 tables | 1,964 | 6,415 | 0 | 53 | **25/25 checks passed** (after fixing the duplicate-skill defect found on the first run) |

**Reconciliation, demo company:**

| Item | Source | Migrated |
| --- | --- | --- |
| Employee profiles | 49 (plus the legacy admin placeholder) | 49 |
| Login identities | 50 | 50 |
| Monthly compensation | EGP 1,472,000.00 | EGP 1,472,000.00 |
| Agreement value | EGP 1,230,000.00 | EGP 1,230,000.00 (billing schedules sum to each agreement's value) |
| Payments | EGP 615,000.00 | EGP 615,000.00 |
| Time logged | 1,800 minutes | 1,800 minutes |
| Project budgets | EGP 1,083,000.00 | EGP 1,083,000.00 |
| Client media spend (kept out of revenue) | EGP 216,600.00 | EGP 216,600.00 |

Also verified:

- Proposal totals recomputed from lines equal the legacy totals (0 mismatches).
- Leave balances reconcile for every person-year (0 mismatches).
- Task status distribution is preserved.
- Compensation appears only in `COMP` records; no password hashes or tokens are carried over.
- Re-runs are byte-identical.

The full reports are in [reports/](reports/).

**Not yet testable:** the **load** step and the post-load checks need the new platform's importer (R1). The interchange output is ready for it.

## 5. Backup strategy

| Stage | Backup |
| --- | --- |
| Before extraction | SHA-256 of the original database file. An online-backup **copy** is kept in an encrypted, access-controlled location for the retention period agreed with the agency (default: until 90 days after go-live). The original stays in place, untouched |
| Uploaded files (if any are referenced) | Copied with their checksums. The manifest records the SHA-256 per file. Missing files go to rejects |
| Interchange output | Stored encrypted. Restricted archives (payroll, complaints, candidates, attendance, HR history, audit) are encrypted with the cell key and accessible only to the tenant Owner and HR. Retention follows the agency's legal requirements |
| Target | The new tenant is created fresh. The cell's PITR and snapshots (RELIABILITY_AND_DR_PLAN §4) cover it from the first load |

## 6. Rollback strategy

| When | Rollback |
| --- | --- |
| Validation fails | Nothing has been loaded. Fix the transform or the data at the agency side, re-extract, re-run. The original is unchanged |
| Load fails partway | The importer loads into a **new tenant in status `migrating`**. Rollback is a tenant purge (MULTI_TENANCY §6) and a re-run. Deterministic IDs make re-runs identical |
| Problems found during the parallel run | The legacy system remains the system of record until sign-off. Discard the new tenant, or apply audited corrections, then re-run the reconciliation |
| After cutover | The legacy database copy and the frozen legacy app remain available **read-only** for the agreed period (default 90 days). Corrections are made in the new platform with audit, never by re-importing over live data |

## 7. Cutover plan (per agency)

1. **Dry run (T-14 days):** copy, profile, transform, validate. The review queue goes to the agency.
   `make pilot-rehearsal` rehearses steps 1, 3 (the copy), 4 and 5 on this Mac, timed, from a legacy company's database to one person of each role signed in; the first record is [reports/pilot-rehearsal-2026-12-14.md](reports/pilot-rehearsal-2026-12-14.md).
2. **Review sign-off:**
   - The Owner confirms the role mappings, agreement types and billing schedules.
   - Finance confirms the tax treatment of legacy invoices, unallocated receipts and the legal-entity tax data.
   - HR confirms the leave adjustments.
3. **Freeze (T-0):** stop the legacy app (or put it in maintenance or read-only mode) **and its scheduler**. Hash the database. Final extraction runs from a copy taken after the freeze. This addresses the source drift observed in this phase.
4. **Final run:** transform, validate (must be 25/25), load into the new tenant, post-load reconciliation.
5. **Access:** the agency tells its people they can sign in. **Legacy password hashes are never migrated**, and no e-mail address is taken as verified: everyone chooses a password with "Forgot password", confirms the address, and enrols MFA where their role requires it (ADR-0051).
6. **Parallel run:**
   - Legacy stays read-only for reference. The new platform is the system of record.
   - One month-end close completed in the new platform is the retirement criterion (PRODUCT_ROADMAP).
7. **Retirement:**
   - Archive the legacy database copy and files as encrypted records.
   - Decommission the legacy server.
   - Delete the copies after the retention period (with an audit record).

## 8. Legacy replacement (functional)

| Legacy capability | Replacement | Gap during transition |
| --- | --- | --- |
| HR records, leave, organization | R1 People module | — |
| CRM, quotations, contracts, projects, tasks, deliverables, time | R1 | Legacy time had no approval. Imported timesheets are marked historical and approved |
| Invoices and payments | R1 Finance (with e-invoicing) | Legacy invoices are imported as history, without tax lines; they were never e-invoiced |
| KPIs and evaluations | Data migrated now; the module ships in **R3** | Agencies needing evaluations before R3 keep the legacy read-only view, or an export |
| Payroll, attendance, recruitment, complaints, surveys, learning, monthly reports | **Out of scope** (Gate 3): restricted archives | Payroll moves to the agency's payroll provider. Archives are retained for legal reasons and are exportable |
| AI history, notifications, sessions | Not migrated (privacy minimization, transient data) | — |

## 9. Risks

| Risk | Mitigation |
| --- | --- |
| A real customer's data has defects the demo data did not have | The profiler runs first. Rejects and review are explicit. Several dry runs before cutover |
| Inferred agreement types or billing schedules are wrong | Each one is a review item, confirmed by the Owner before load |
| The source changes during migration | Freeze step; hash comparison before and after the final extraction |
| Restricted archives exposed | Encrypted storage, Owner and HR access only, retention limits |
| Odoo data exists but is out of scope | **Open: confirm scope** |
