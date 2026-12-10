# ADR-0051: The legacy importer

- **Status:** Accepted (10 Dec 2026, with slice S1.12 part 5a, under the continuous-execution mode the user set on 3 Dec 2026). Its design decisions (S1.12 decisions 28 to 38) were confirmed by the user on 10 Dec 2026.
- **Rules:** FR-MIG-01 (import an agency from the legacy platform); N-24 (only an interchange that passed all 25 validator checks, with its review queue signed off, is loaded, and the load is reconciled again); MIGRATION_STRATEGY §3 (the interchange format) and §7 (the cutover plan); SECURITY_ARCHITECTURE §4 (MFA) and §5 (restricted data).
- **Context documents:**
  - the migration toolkit (`docs/migration/tools`: `transform.py`, `validate.py`) and its interchange format 1.0;
  - ENTITY_AND_FIELD_MAPPING (legacy tables to Northstar records) and DATA_QUALITY_REPORT;
  - ADR-0047 (plans and seats), ADR-0050 (onboarding).

## Decision

1. **A new `migration` context with one entry point: the operator's command** `manage.py import_legacy <dir> --signed-off-by "<who and when>" [--seats N] [--country EG] [--dry-run] [--report file]`. It has no API and no screen in R1. Four import contracts guard it; no other context imports it.
2. **Nothing is read until the interchange is proven untouched and valid:**
   - its `format_version` is 1.0;
   - every file listed in the manifest has the SHA-256 recorded there, and only listed files are read;
   - the validator's report shows all 25 checks passed;
   - the review queue was signed off (the sign-off text is stored);
   - the organization does not exist yet: an import always creates a new organization, with the interchange's organization id.
3. **One transaction.** The import creates the organization, loads everything, keeps the rest aside, then reconciles against the database. Any failure, including a reconciliation difference, rolls everything back. `--dry-run` does the whole import and then rolls it back, so the reconciliation can be read first.
4. **Records are loaded through a legacy loader in each owning context, not through the everyday use cases.** The everyday use cases create today's records (a leave request starts pending, pay starts from today, a person is invited). A legacy agency's records come with their history: decided leave, past pay, balances built over years. Each owning context gives one function that writes its own records as they were, keeping the interchange's ids:
   - `finance.application.legacy`: the legal entity;
   - `iam.legacy`: identities, memberships, roles and extra data classes;
   - `org.application.legacy`: the departments and teams, homes and leaders;
   - `people.application.legacy`: the skill, position and seniority catalogues, profiles, pay, assessed skills, the work week, leave types, requests and ledger, and holidays.
   The import is audited once (`legacy_import.completed`, with the counts, the sign-off and the number of review items).
5. **What becomes what (part 5a: the organization and its people):**
   - every legacy login becomes a staff membership with its roles mapped (`organization_owner` to Owner, `sales_representative` to Sales Rep, and so on); a data class the roles lack becomes an extra class grant; legacy team access makes the person a lead of that team;
   - a deactivated login, or an ended employee, becomes a membership that has left, with its history kept;
   - the first current legacy Owner is recorded as the author of imported pay, skill assessments, homes and leaders;
   - departments and teams become the organization tree; a department whose name says "sales" becomes the Sales Department; a team without a department becomes a department;
   - the legacy company becomes the default legal entity (country from the interchange or `--country`; document prefix from the company's initials);
   - the leave type that carries the yearly entitlements becomes the balance; other legacy types that deducted days draw from it; leave types counted in hours, pending requests and skills declared without a level are kept aside;
   - the legacy ledger is kept as it was (entitlements as accruals, usage, unexplained differences as adjustments); imported leave types have no yearly policy, so HR sets next year's;
   - the legacy phone, the only one the legacy kept per person, becomes the protected personal phone.
6. **Everything else is kept aside, as it was**, in `HeldRecord`: every entity Northstar does not load yet (CRM, commercial, delivery, time and finance until parts 5b and 5c; employment terms, KPIs, evaluations), and every legacy archive. Restricted ones (payroll, cases, candidates, attendance, HR history, performance, personal and health data) are encrypted with the field keys. `ExternalId` records which legacy row each record came from.
7. **No legacy password and no verified e-mail address.** People choose a password with "Forgot password", confirm their address at the first sign-in, and enrol MFA where their role or data classes require it.
8. **Seats:** an import whose current people exceed the plan's seats is refused; the operator passes `--seats`, as with `set_plan`.
9. **The reconciliation after loading** compares, with the validator's own figures where it has them: employee profiles, logins, the monthly pay total, every person's leave balance per year, the records kept aside per entity, and the legacy ids recorded. The outcome, the counts, what was kept aside and the review queue (the interchange's and the importer's own items) are stored in `LegacyImport`, one per organization.

## Consequences

- MIGRATION_STRATEGY §3 said the importer would use "the normal application services". Point 4 replaces that: history cannot pass through use cases that create today's records. The loaders are short, sit with the records they write, and are covered by the import tests.
- The interchange's ids are kept, so a record's legacy id, its interchange id and its Northstar id stay linked, and running the same import twice is refused.
- Records kept aside are not visible in the product yet. Parts 5b and 5c load CRM, commercial, delivery, time and finance from the same interchange format; the archives stay as encrypted history.
- No e-mail is sent by the import. Telling people they can sign in is part of the agency's cutover (MIGRATION_STRATEGY §7); an invitation step may come with part 5c.
- Imported people confirm their e-mail address after choosing a password: two e-mails instead of one, so no address is trusted without proof.
