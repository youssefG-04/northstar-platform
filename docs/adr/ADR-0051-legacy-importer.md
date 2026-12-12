# ADR-0051: The legacy importer

- **Status:** Accepted (10 Dec 2026, with slice S1.12 part 5a, under the continuous-execution mode the user set on 3 Dec 2026). Its design decisions (S1.12 decisions 28 to 38) were confirmed by the user on 10 Dec 2026. Part 5b's (points 10 to 18; S1.12 decisions 39 to 48) were confirmed on the same day. Of part 5c's (points 19 to 27; S1.12 decisions 49 to 59), 49 to 53 were confirmed on the same day and 54 to 59 on 12 Dec 2026. Of part 5d's (points 28 to 34; S1.12 decisions 60 to 67), 60 to 62 were confirmed on 12 Dec 2026 and 63 to 67 are listed for confirmation.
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
6. **Everything else is kept aside, as it was**, in `HeldRecord`: every entity Northstar does not load yet (delivery, time and finance until part 5c; billing schedules, legacy list prices and CRM custom fields; employment terms, KPIs, evaluations), and every legacy archive. Restricted ones (payroll, cases, candidates, attendance, HR history, performance, personal and health data) are encrypted with the field keys. `ExternalId` records which legacy row each record came from.
7. **No legacy password and no verified e-mail address.** People choose a password with "Forgot password", confirm their address at the first sign-in, and enrol MFA where their role or data classes require it.
8. **Seats:** an import whose current people exceed the plan's seats is refused; the operator passes `--seats`, as with `set_plan`.
9. **The reconciliation after loading** compares, with the validator's own figures where it has them: employee profiles, logins, the monthly pay total, every person's leave balance per year, the records kept aside per entity, and the legacy ids recorded. The outcome, the counts, what was kept aside and the review queue (the interchange's and the importer's own items) are stored in `LegacyImport`, one per organization.

### Part 5b: CRM and commercial (S1.12 decisions 39 to 48)

10. **The CRM and commercial contexts each gain a legacy loader** (`crm.application.legacy`, `commercial.application.legacy`), called after the people. Every CRM record passes the field rules a typed-in record passes (`clean_company`, `clean_contact`, `clean_lead`, `clean_opportunity`, `clean_activity`, `check_stages`):
    - an optional value they refuse (an e-mail, a phone, a website), or one another record already holds where Northstar keeps it unique, is left empty and listed in the review queue;
    - a record that cannot exist without what was refused (a company with no name) is kept aside, with the records that depend on it (its contacts, opportunities, proposals and agreements; activities with nothing left to link to);
    - a company name entered twice is imported as "Name (2)", to be merged in Northstar.
11. **The legacy pipeline becomes the default pipeline**, its stages in order; a missing won, lost or open stage is added. Won and lost opportunities are closed and credited to their owner and the owner's home unit; records keep their owners, including people who left (ADR-0029 home units).
12. **The agency's own lead statuses are mapped**: every status past first contact is "qualified", lost ones "disqualified", and a lead that became an opportunity "converted". What Northstar has no field for (a lead's legacy status, qualification and score; a contact's role) is added to the record's notes.
13. **Proposals keep their versions under one number**, and proposals and agreements are numbered in the legal entity's series (PR, AG) in the order they were created. A proposal's issue date is its creation date; its status is the client's answer when there was one. A legacy discount is spread over the lines so the total is the legacy total to the minor unit.
14. **Legacy lines carry no tax**: proposals and agreements are imported without tax for finance to confirm.
15. **An agreement gets one approved version** (a draft one when it was a draft), with the accepted proposal's lines when they add up to its value, otherwise one line for its value. Retainers come without a monthly fee. Opportunities with an agreement are converted (L-5).
16. **Billing schedules wait for the invoices** (part 5d, point 31), so what was already billed is settled and nothing is billed twice.
17. **Activity due times** were the agency's local time and are converted with the organization's time zone.
18. **The reconciliation after loading** adds: every CRM and commercial record of the interchange is loaded or kept aside, by entity; agreement value by currency, loaded plus kept aside, equals the validator's; every proposal's total equals its legacy total.

### Part 5c: delivery and time (S1.12 decisions 49 to 59)

19. **The delivery and resourcing contexts each gain a legacy loader** (`delivery.application.legacy`, `resourcing.application.legacy`), called after the commercial records. They write history as it was and re-run no workflow. An imported project does not build its template's phases and tasks. Nothing opens an approval request, so the import notifies nobody before cutover.
20. **Work waiting for a review is imported one step back.** A task waiting for its quality approval is in progress, and a deliverable in review is a draft that keeps its link; their people send them again. Northstar decides a review through its approval request: opening one during the import would notify approvers before cutover, and would fail when nobody can approve.
21. **Projects** are numbered PJ-year-number in the order they started. A project is billable only on an imported agreement of its own client that was approved at some time (L-11); otherwise it is imported as not billable and listed. It keeps its legacy manager, who is listed when their imported role cannot manage projects; with none, the importing Owner manages it. The manager, and any risk owner who was not a member, become members. A template's workflow steps become its phases.
22. **Tasks** keep their assignee, team, priority and dates:
    - Blocked and Revision Required become in progress, with the legacy status in the description;
    - an open task with nobody assigned goes to the backlog;
    - a done task has no completion date, since the legacy platform kept none.

    Legacy-only facts (complexity, quality score, actual hours, delay, required skills) go in the description. Dependencies load only between two tasks of one project, without loops.
23. **A deliverable keeps one version**: the legacy's current asset, with its brief, publish date and legacy version in the version's note. A decided one shows its last legacy review's reviewer and comment, never its contributor's own; requested changes open version 2. Every legacy review is also kept aside as it was. A deliverable type's legacy fields become required long-text fields; a field a deliverable filled that its type lacked is added as optional; a kind with no type gets a type of that name.
24. **Campaigns** keep their client, project, channel, dates, status and media budget. An active campaign past its end date stays active and gives the reason "Still active in the legacy platform on <migration date>" (D-10).
25. **What Northstar has no place for yet is kept aside next to the loaded record**: a project's money budget (Northstar budgets hours by job role), and a campaign's media spend and legacy results (campaign results come in R2).
26. **Time**:
    - every legacy week is imported approved, by nobody, with the legacy note, so its time is locked (N-3);
    - entries carry no cost or sell rate, as for any task without a job role (legacy tasks had none);
    - an entry is billable only on a billable project;
    - records of the same person, task and day are added together while they fit in a day; the rest are kept aside, with time whose task or person was not imported.
27. **The reconciliation after loading** adds:
    - every delivery and time record, by entity, found in Northstar by its interchange id or kept aside (a record added to another counts with it);
    - the time logged, the project budgets total and the client media spend total, against the validator's figures, with kept-aside records read back from the database.

### Part 5d: invoices, payments, billing schedules and costs (S1.12 decisions 60 to 67)

28. **The billing context gains a legacy loader** (`billing.application.legacy`), called after delivery and time; the commercial loader gains the billing schedule. Nothing re-runs a workflow: no invoice is numbered from a series, sent, e-invoiced or announced.
29. **Legacy invoices are history.** Each keeps its legacy number, dates and total, with one manual line, no tax and the reason "imported from the legacy platform as it was". An issued one is first written as a draft with its line, then issued in place, as Northstar issues one: its exchange rate (1 in the legal entity's currency, otherwise the rate on its issue date) and parties frozen; from then on the database refuses any change (L-13). It is issued by nobody. A cancelled one is void and a draft a draft, both without a number, the legacy number on the line's reason. A second issued invoice with the same number, one in a foreign currency with no rate, or one whose client or agreement was not imported, is kept aside with its lines.
30. **Payments** keep their client, currency, amount, date and reference, with the method "other" and their agreement's number in the note. An empty reference becomes LEGACY-<legacy id>; one repeated for the same client is numbered "(2)" (L-14). An allocation loads only to an issued invoice in the payment's currency, within what both have left; what a payment does not settle is its client's credit.
31. **Billing schedules** load on each agreement's current version, due at its start for a trigger like "approval" and at its end otherwise. Items are settled in sequence against the agreement's imported issued invoices, in issue order: an item they cover in full points to the invoice that reached it, so an invoice run never bills it again (S1.7). Every other item is open, with one review item per agreement. Payments settle no item: they do not say which item they paid.
32. **Project costs are kept aside** as they were until vendor bills (FR-FIN-09, R2).
33. **The reconciliation after loading** adds: every invoice, invoice line, payment, allocation, schedule item and project cost, by entity, found by its interchange id or kept aside; payments and invoices by currency, and each agreement's billing schedule total, loaded plus kept aside, against the validator's figures.
34. **The final reconciliation report**: `--report <file>.md` writes each reconciliation item with its legacy and Northstar figures, what was loaded and kept aside, and the review queue counted by record type, with no personal details (`--report <file>.json` keeps the full outcome).

## Consequences

- MIGRATION_STRATEGY §3 said the importer would use "the normal application services". Point 4 replaces that: history cannot pass through use cases that create today's records. The loaders are short, sit with the records they write, and are covered by the import tests.
- The interchange's ids are kept, so a record's legacy id, its interchange id and its Northstar id stay linked, and running the same import twice is refused.
- Records kept aside are not visible in the product yet; project costs and campaign results come with vendor bills and campaign results (R2), and the archives stay as encrypted history.
- No e-mail is sent by the import. Telling people they can sign in is part of the agency's cutover (MIGRATION_STRATEGY §7); R1 has no invitation step for imported people.
- Imported people confirm their e-mail address after choosing a password: two e-mails instead of one, so no address is trusted without proof.
