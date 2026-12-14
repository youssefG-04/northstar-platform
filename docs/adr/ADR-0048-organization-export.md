# ADR-0048: The organization's export

- **Status:** Accepted (10 Dec 2026, with slice S1.12 part 2, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** FR-TEN-05 ("tenant data export: all records and files, machine-readable"); N-20 ("organisation export needs Owner step-up and expires"); N-23 (step-up for privileged actions); NFR-PERF-04 (a 100-user export in under 15 minutes); API_SPECIFICATION (`POST /organization/export` → job); screen S-75.
- **Context documents:**
  - USER_ROLES_AND_PERMISSIONS: `data.export_org` is a privileged permission, held by the Owner;
  - ADR-0009 (file storage: private bucket, signed links valid for at most 5 minutes);
  - ADR-0007 (tenant-aware background tasks).

## Decision

1. **The Owner asks for it, and confirms their password.** Asking for an export and downloading one both need `data.export_org:manage`, which only the Owner holds, and a sign-in in the last 5 minutes (step-up). Asking, finishing, failing, downloading and deleting are each audited (`organization.export.*`).
2. **A worker builds it.** `POST /organization/export` answers 202 with the export, queued. A task (`lifecycle.export`) builds the archive inside the organization's tenant context, so row-level security limits every read to the organization. One export is built at a time: asking again while one is being built returns that one. A failure is recorded and another can be asked for. Since S1.13 part 3c, at most one an hour: asking again within the hour after one is ready is refused with `export.too_soon` (ADR-0055).
3. **What the archive holds.** One zip file:
   - `manifest.json`: format, organization, and for every entry its path, size, SHA-256, rows, columns and the columns left out;
   - `README.txt` in English and Arabic;
   - `organization.json` and `people.jsonl` (everyone with a membership: name, e-mail, language, type, status);
   - `tables/<table>.jsonl`: every tenant table, found through the app registry, one JSON object per row keyed by column name;
   - `binary/<table>/<id>.<column>`: binary values, such as the PDFs of issued invoices and credit notes;
   - `files/<file id>/<name>`: every uploaded file whose malware scan passed. A file whose stored object is missing is listed in the manifest as missing, and the export goes on.

   Rows stream from the database and files from storage, so a large organization does not fill the worker's memory.
4. **What it leaves out.**
   - Platform machinery: the outbox, request idempotency keys, handled-event records, and the exports themselves.
   - Secrets and their stand-ins: every `*_hash` column (invoice links, decision links, invitations), every `*_encrypted` column, and the index of national ID numbers.
   - Identity numbers in clear: national ID and passport numbers are kept encrypted and are not exported at all.
5. **The archive is kept a week, the link minutes.** The archive sits in the organization's prefix of the private bucket, encrypted like other files, for 7 days. A daily job (`lifecycle.expire_exports`) then deletes it; the export's row stays, as the record. A download is a signed link valid for the file-download time (at most 5 minutes), always an attachment.
6. **A new `lifecycle` context, downstream.** It reaches files and people only through public functions (`available_files`, `file_chunks`, `keep_export`, `export_url`, `drop_export`; `directory.people`). Nothing depends on it, and its domain module is pure Python (import-linter: four contracts).

## Consequences

- Every new tenant table is exported without a change here. A column whose name ends in `_hash` or `_encrypted` is left out by construction; any other secret column must use one of those suffixes, or be added to the domain's list.
- The timing in NFR-PERF-04 was measured on 12 Dec 2026 (S1.12 part 5d), on the imported legacy demo grown to 100 people with a year of activity (24,010 time entries, 150,003 audit events, 300 files of 1 MB): the worker built the archive (190,912 rows, 323 MB) in 19.5 seconds, against 15 minutes. Files dominate the time: at that rate, 15 minutes covers about 14 GB of files.
- Tables are read one after another, each at the moment it is read; an export taken while people work may show a record created during the export in one table and not in another.
- Closing an organization, and the purge after its retention period, stay manual in R1 (approved 7 Dec 2026). The export is what an organization takes with it.
