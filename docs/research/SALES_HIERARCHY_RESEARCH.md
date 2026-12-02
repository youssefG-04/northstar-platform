# Sales hierarchy and permissions: market research and design

**Status:** Research complete; design accepted and implemented ([ADR-0029](../adr/ADR-0029-sales-hierarchy-and-hierarchical-scopes.md)). 2 Dec 2026.
**Requirement:** a four-level sales organization (Sales Director → Sales Managers → Team Leaders → Sales Representatives) with access enforced by the API.

## 1. How established products do it

| Product | What a user can do | Which records they can see | Hierarchy | Exceptions and cross-team access |
| --- | --- | --- | --- | --- |
| **Salesforce** | Profiles and permission sets. Separate permissions such as *Transfer Record* and *Export Reports* | Organization-wide defaults set the baseline (Private, Public Read Only, Public Read/Write); every other mechanism only **widens** access | **Role hierarchy:** users above a role see the records of users below it. **Territories** for account and opportunity access, with territory forecasts | Sharing rules (by group or criteria), manual sharing per record. Delegated approvers for approvals |
| **Microsoft Dynamics 365 / Dataverse** | Security roles with privileges per table | Each privilege has an **access level**: User, Business Unit, Parent:Child Business Units, Organization | A **business-unit tree** (one parent each). Optional *hierarchy security* by manager or by **position**, with a depth limit; direct reports are writable, deeper levels read-only | Owner teams and access teams; record sharing. Moving a user to another business unit moves their records **by default** (a setting can keep them) |
| **HubSpot** | Permission sets per user | Per object: *Everything*, *Their team's*, or *Owned only* | Teams with **nested child teams** (Enterprise): team-level access reaches members of child teams | Record sharing; an *Unassigned* option; **export is a separate permission**, with export approvals above a record threshold and an export log |
| **Zoho CRM** | Profiles | Organization default (Private, etc.) | **Role hierarchy:** superiors see subordinates; peers don't unless *Share data with peers* is on | Data sharing rules; territories (an account can be in up to 10, a deal in one) |
| **Pipedrive** | Permission sets | **Visibility groups:** owner, owner's group, owner's group and sub-groups, or everyone | Group and sub-group tree (higher tiers) | Deal *followers*; a "deals admin" permission sees everything |
| **Odoo** | Groups | Only *Own documents* or *All documents* | The sales team's "Team Leader" field **grants no access**; team scoping needs custom record rules or paid add-ons | Record rules |

### What the market teaches

1. **Two separate axes**, in every serious product: *what you can do* (role or permission set) and *which records* (a visibility scope). Pipedrive says it most plainly: visibility groups versus permission sets. Northstar already has this split (ADR-0014: capability × scope).
2. **Hierarchy should follow the organization, not individual manager fields.**
   - Salesforce advises keeping the role hierarchy for management and reporting, and using territories for account access.
   - Dynamics' business-unit levels (*User → Business Unit → Parent:Child → Organization*) are the cleanest model and map almost one to one onto our scopes (O → T → D → A).
   - Manager-field chains, such as Dynamics' manager hierarchy, break on vacancies and need depth limits.
3. **Restrictive default; grants only widen.** Salesforce states this explicitly (organization-wide defaults are the floor, everything else adds access). It is the safe design, and it matches our fail-closed policy.
4. **Peers don't see each other by default** (Zoho, Salesforce Private). Representatives see only their own records, as the requirement says.
5. **Export is its own permission** (Salesforce *Export Reports*, HubSpot export permission, approvals and log). It is the main exfiltration path.
6. **Reassignment is its own permission** (Salesforce *Transfer Record*).
7. **Vacancies need care.** Salesforce forecasts drop a branch with no forecast manager; placeholder managers are a workaround. A unit-based hierarchy avoids this: the unit still exists, and its parents' leaders still see it.
8. **Moving a person between units must be explicit about their records.** Dynamics moves records with the user by default, but lets you keep them. HubSpot stamps a *team* on the record from the owner's main team.
9. **Delegation is time-bound and narrow.** Salesforce delegated approvers can approve or reject but not reassign.
10. **Weak spots to avoid:**
    - Odoo's leader field grants nothing, so admins bolt on rules.
    - HubSpot's team access is a single scope per object, with nested teams only in Enterprise.
    - Zoho territories are irreversible once chosen ("you cannot go back").

## 2. Recommended architecture for Northstar

**Capability × scope (existing RBAC)** plus a new **organizational-unit tree** that resolves the hierarchical scopes. This is Dynamics' model, taking from the others: HubSpot's team stamp on records, Salesforce's separate transfer and export permissions, and Salesforce's time-boxed delegation.

### 2.1 The five questions, answered separately

| Question | Mechanism |
| --- | --- |
| 1. What can a user **do**? | Role templates grant `capability:action` permissions (existing) |
| 2. Which **records**? | Each grant has a scope: **O** own, **T** units the member leads and their sub-units, **D** the department the member heads and its sub-units, **C** assigned client accounts, **A** organization. Resolved in SQL on every query (existing policy module) |
| 3. Which **organizational units** can they manage? | **Unit leadership:** lead or time-boxed delegate, with start and end, audited. Structure changes need `sales.structure:manage` within the actor's led subtree |
| 4. Which **reports and metrics**? | Reports aggregate **only** rows the same scope allows (`scope_filter`). There is no separate data path. Results are attributed to the unit stamped at the time of the event, so history stays correct after moves |
| 5. What needs **extra permission or approval**? | Reassigning ownership (`crm.reassign`), export (`crm.export`), structure and leadership changes (`sales.structure`), delegation, and quota edits (never one's own). Discount approval stays under SOD-1 |

### 2.2 Organization model

```
Sales (department)                         ← Sales Director leads
├─ Enterprise Sales (group)                ← Sales Manager A leads (one manager can lead several groups or teams)
│  ├─ Enterprise Team 1 (team)             ← Team Leader leads; Representatives are members
│  └─ Enterprise Team 2 (team)
└─ SMB Sales (group)                       ← Sales Manager B
   └─ SMB Team (team)
```

- **`OrgUnit`:** kind (department, group, team), names in Arabic and English, parent, and a materialized path for subtree queries. A unit belongs to one parent, so a team still belongs to one department (DOMAIN_MODEL).
- **`UnitMembership`:** a person's home team, effective-dated. A move closes the old row and opens a new one, so history is kept.
- **`UnitLeadership`:** lead or delegate, effective-dated. Several leaders may share a unit (overlapping responsibilities).
- **Records carry `owning_unit`:** the owner's team, stamped when the owner is assigned (as HubSpot does).
  - Access queries filter on an indexed column, not on a live join through people.
  - Moving a person is an explicit, audited operation: their records follow (the default, as in Dynamics), or they are reassigned to someone in the old team.

**Scope resolution:**

- **O:** owner = me.
- **T** and **D:** `owning_unit` is in the subtree of a unit I currently lead or am a delegate for, **or** owner = me.

A vacant unit (no leader) stays visible to its ancestors' leaders. A Director with scope D sees only the Sales department's subtree, never other departments, and has no non-sales capabilities.

### 2.3 Default matrix for the four sales roles

| Capability | Sales Director | Sales Manager | Team Leader | Sales Rep |
| --- | --- | --- | --- | --- |
| Clients and contacts (`crm.companies`) | D | T | T | O |
| Leads, deals, activities (`crm.pipeline`) | D | T | T | O |
| Reassign records (`crm.reassign`) | D | T | T | — |
| Export (`crm.export`) | D | T | T | — |
| Sales structure: units, members, leaders, delegation (`sales.structure`) | D | T | — | — |
| Sales targets: set, never one's own (`sales.targets`) | D | T | R:T | R:O |
| Sales performance reports (`sales.reports`) | R:D | R:T | R:T | R:O |
| Proposals: create / approve discount | D / D | T / T | T / — | O / — |
| Service catalogue | R:A | R:A | R:A | R:A (prices) |
| Finance, people, delivery, settings | — | — | — | — |

## 3. Security properties

- Every rule is enforced server-side by the same `scope_filter` SQL. This covers lists, details, search, filters, imports and exports, reports, and every write. IDs out of scope return **404**, which discloses nothing. Writes are checked **after** the change (L-2), so a reassignment cannot move a record out of the caller's own reach.
- Leadership and delegation grants are effective-dated and audited. A delegate cannot re-delegate, and cannot receive more than the delegator holds.
- Organizational changes are transactional and audited. Closing a leadership row removes access at once: there is no cache, because scopes resolve per query.
- Tenant isolation is unchanged: every new table has RLS and composite foreign keys, and joins the generated isolation suite.

## 4. Sources

Official product documentation, read on 2 Dec 2026. Odoo has no official page on team-scoped access; the Odoo row relies on community forum answers and third-party modules.

- **Salesforce**
  - [Organization-Wide Sharing Defaults](https://help.salesforce.com/s/articleView?language=en_US&id=platform.security_sharing_owd_about.htm&type=5)
  - [Sharing and Record Access Features](https://help.salesforce.com/s/articleView?id=sf.managing_the_sharing_model.htm&language=en_US)
  - [Create a Role Hierarchy (Trailhead)](https://trailhead.salesforce.com/content/learn/modules/data_security/data_security_roles)
  - [Sales Territories Concepts](https://help.salesforce.com/s/articleView?language=en_US&id=sf.tm2_territory_mgmt_overview.htm&type=5)
  - [Territory Forecasts](https://help.salesforce.com/s/articleView?id=sf.forecasts3_territory_forecasts_overview.htm&language=en_US&type=5)
  - [Define Forecast Managers and Their Subordinates](https://help.salesforce.com/apex/HTViewHelpDoc?id=forecasts3_setting_up_your_forecasts_hierarchy.htm)
  - [User Profile permission descriptions (Transfer Record, Export Reports)](https://help.salesforce.com/s/articleView?language=en_US&id=000386319&type=1)
  - [Classic approval delegated approvers](https://help.salesforce.com/s/articleView?language=en_US&id=approvals_change_approval_user_pref.htm&type=0)
- **Microsoft Dynamics 365 / Dataverse**
  - [Security roles and privileges (access levels)](https://learn.microsoft.com/en-us/power-platform/admin/security-roles-privileges)
  - [Hierarchy security](https://learn.microsoft.com/en-us/power-platform/admin/hierarchy-security)
  - [Ownership-based security](https://learn.microsoft.com/en-us/power-platform/admin/wp-security-cds)
  - [Create or edit business units](https://learn.microsoft.com/en-us/power-platform/admin/create-edit-business-units)
  - [SetBusinessSystemUser (moving a user, with or without records)](https://learn.microsoft.com/en-us/power-apps/developer/data-platform/webapi/reference/setbusinesssystemuser?view=dataverse-latest)
- **HubSpot**
  - [User permissions guide](https://knowledge.hubspot.com/user-management/hubspot-user-permissions-guide)
  - [Create and manage teams](https://knowledge.hubspot.com/user-management/create-and-manage-teams)
  - [Assign access to records](https://knowledge.hubspot.com/records/assign-access-to-records)
  - [Share records](https://knowledge.hubspot.com/records/share-records)
  - [Require approvals for exports](https://knowledge.hubspot.com/import-and-export/export-approvals)
  - [Export log](https://knowledge.hubspot.com/import-and-export/view-a-log-of-your-users-exports-in-your-account)
- **Zoho CRM**
  - [Role management](https://help.zoho.com/portal/en/kb/crm/security-control/role-management/articles/role-management-introduction)
  - [Data sharing rules](https://help.zoho.com/portal/en/kb/crm/security-control/manage-data-sharing/articles/data-sharing-rules)
  - [Territory management](https://help.zoho.com/portal/en/kb/crm/security-control/territory-management/articles/territory-management)
- **Pipedrive**
  - [Visibility groups](https://support.pipedrive.com/en/article/visibility-groups)
  - [Visibility and permissions overview](https://support.pipedrive.com/en/article/visibility-and-permissions-overview)
- **Odoo** (community sources)
  - [Restrict visibility between sales teams (forum)](https://www.odoo.com/forum/help-1/crm-v13-how-to-restrict-visibility-between-sales-teams-166998)
  - [CRM Access Sales Team Leader (app store module)](https://apps.odoo.com/apps/modules/13.0/crm_access_team_leader)
