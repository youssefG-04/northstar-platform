# ADR-0050: The onboarding wizard and template packs

- **Status:** Accepted (10 Dec 2026, with slice S1.12 part 4, under the continuous-execution mode the user set on 3 Dec 2026). Its design decisions were confirmed by the user on 10 Dec 2026.
- **Rules:** screen S-02 (onboarding wizard: legal entity, template pack, import, invites, integrations); workflow 2.5 (template packs, activation checklist); journey J1 (a new agency's first day); N-22 (all-or-nothing CSV import, reused).
- **Context documents:**
  - the legacy platform's catalogue (HR-PLatform `backend/platform_setup.py` and `migrations/005_company_platform.sql`): services, project workflows, department delivery workflows, positions;
  - ADR-0047 (plans), ADR-0048 and ADR-0049 (the other parts of S1.12).

## Decision

1. **A new `onboarding` context** keeps one row per organization: the steps the person marked done or skipped, the pack applied (when and by whom), what the pack created, and when setup was finished (by whom). It reaches other contexts only through their public functions; four import contracts guard it.
2. **Five steps, then a review.**
   - Three steps are found done from the organization's own records, whatever was marked: a legal entity exists; a pack was applied; someone other than the first Owner was invited or works here.
   - Importing clients is marked done by hand, because an import may be done later from the clients list.
   - Integrations can only be skipped: connectors come in R2.
   - Finishing needs every step done or skipped. It is recorded once.
3. **Three template packs, from the legacy catalogue:** social and performance (3 services), creative and production (4), and full-service (all 7). A pack holds skills, positions with their skills, job roles, deliverable types with their brief fields, services with their unit and effort per role, and a project template per service (one phase per legacy workflow step, its task on the step's role, a milestone at the end). The packs are data in code (`domain/packs.py`), with Arabic names.
4. **A pack is copied through each context's own use cases** (people taxonomy, commercial catalogue, delivery types and templates). Every record is validated and audited as if typed in, and is ordinary data afterwards. A pack is applied once per organization. Anything already there with the same English name, in any case, is reused rather than duplicated.
5. **No prices and no KPIs are copied.** Rates differ by agency and currency; Northstar has no KPI library yet.
6. **Who:** whoever holds `org.settings:manage` (Owners and Agency Admins) sees and runs the wizard.
7. **Where:** creating an organization opens the wizard. Until setup is finished, the home page shows a card with the steps done and a link back. The wizard has no sidebar entry; it stays at `/onboarding` after setup.
8. **The activation checklist** is read from existing records: a timesheet week approved, an invoice issued (every invoice comes from an agreement), a deliverable approved by a client in the portal. It sends nothing.
9. **Audit:** `onboarding.step_marked`, `onboarding.pack_applied` (with the counts created), `onboarding.finished`.

## Consequences

- Organizations created before this slice have no setup row, so their Owners see the setup card too. Skipping the steps and finishing hides it. The browser-test and demo seed marks its organizations as set up.
- A pack's records can be edited or archived like any other; the wizard does not undo a pack.
- The legacy importer (part 5) brings a legacy agency's own catalogue; an organization moving from the legacy platform skips the pack step.
- The Arabic names and texts of the packs await native review, like the rest of the Arabic interface.
