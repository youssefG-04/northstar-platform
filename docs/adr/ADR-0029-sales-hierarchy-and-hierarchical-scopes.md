# ADR-0029: Sales hierarchy and hierarchical scopes

- **Status:** Accepted (2 Dec 2026). The user approved the four decisions marked *(user decision)*.
- **Research:** [SALES_HIERARCHY_RESEARCH.md](../research/SALES_HIERARCHY_RESEARCH.md): Salesforce, Microsoft Dynamics 365 / Dataverse, HubSpot, Zoho CRM, Pipedrive, Odoo.
- **Extends:** ADR-0014 (policy layer: capability × scope).

## Context

Northstar needs a four-level sales organization: Sales Director → Sales Managers (several teams each) → Team Leaders (one team) → Sales Representatives. Access must be enforced by the API and must survive organizational change: people and teams moving, vacancies, delegation, and history. Before this ADR, the team scope (T) had no teams behind it and resolved to the member's own records.

## Decision

1. **Keep capability × scope** (what you can do × which records). Add an **organizational-unit tree** (new `org` context) that resolves the hierarchical scopes. This is the model of Dynamics 365 business units (*User → Business Unit → Parent:Child → Organization*), which maps onto O → T → D → A.
2. **Units:** department (root, optionally `function = sales`), group (a manager's span), team. Each unit has a materialized path, so a subtree is one indexed prefix match. Moving a unit rewrites its subtree's paths in one statement; cycles and depths above 8 are refused.
3. **People and leaders are effective-dated.**
   - `UnitMembership` is a person's single current home unit.
   - `UnitLeadership` is a lead (open-ended) or a delegate (at most 30 days, never re-delegated).
   - Several leaders may share a unit.
   - Changes close rows rather than overwrite them.
4. **Records carry `owning_unit`**, the owner's home unit when the owner is assigned (as HubSpot stamps a team on records). Scopes filter an indexed column; nothing is joined through people at query time.
5. **Scope resolution:**

   | Scope | Resolves to |
   | --- | --- |
   | O | owner = me |
   | T | own records, plus records whose owning unit is in the subtree of a unit I currently lead or deputize |
   | D | as T, plus **unassigned** records (owning unit outside every sales unit), for leaders of a sales department *(user decision)* |

   Coverage is computed per request, so ending a leadership removes access immediately. A vacant unit stays visible to its ancestors' leaders.
6. **Separate permissions for the dangerous actions**, as Salesforce and HubSpot do:
   - `crm.reassign` changes owners and account managers. The new owner must be in the actor's teams.
   - `crm.export` covers CSV export. Representatives cannot export *(user decision)*.
   - `sales.structure` covers units, placements and leaders, within the actor's own subtree. Nobody reshapes or appoints the leadership of a unit they lead.
   - `sales.targets` and `sales.reports`.
7. **Roles:**
   - **Sales Director**, scope D, is **privileged**: only an Owner grants it (SOD-2). MFA was mandatory *(user decision)* until ADR-0058 removed it. It has no capability outside Sales.
   - **Sales Team Leader** is new, with scope T.
   - Sales Manager (T) and Sales Representative (O) are extended.
8. **Moving a person is explicit about their records:** they *follow* the person (the default, as in Dynamics), or *stay* with the old unit. Hooks run in the same transaction.
9. **Scope of the build** *(user decision)*: the hierarchy, roles and permissions apply now to companies and contacts, with a clients-by-team report. Leads, deals, activities, targets and dashboards (S1.3) reuse the same scopes and the same tests when they are built.

## Alternatives considered

| Option | Why not |
| --- | --- |
| Manager-field chain (Dynamics manager hierarchy, Zoho role hierarchy) | Breaks on vacancies; needs depth limits; a person's records move whenever their manager changes |
| Role hierarchy that mirrors the org chart (Salesforce) | Couples *what you can do* to *where you sit*; Salesforce itself advises using territories for account access |
| Live join through the owner's current team (no stamp) | Every move silently re-exposes a whole book of records; costlier queries |
| Record-level sharing as the main mechanism | An exception tool, not a hierarchy. Deferred (it may be added for individual exceptions) |
| Territories | Overkill before account-based selling; Zoho's choice is irreversible |

## Consequences

- One generic org tree serves sales now, and departments and teams for people later (S1.1).
- Every future sales object registers O, T, D and C rules once and inherits lists, details, search, exports, reports and writes.
- A team leader with scope T but no leadership sees only their own records: fail-closed.
- The generated isolation and policy-matrix suites cover the org and CRM routes for all 18 roles. An architecture test now fails on duplicate API schema names: two `MemberOut` classes had silently overwritten each other in the OpenAPI contract.
