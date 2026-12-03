# ADR-0033: The delivery context: projects, tasks, deliverables and the "assigned projects" scope

- **Status:** Proposed (3 Dec 2026), for review with slice S1.5a. The user chose two review stops (S1.5a: projects, tasks, deliverables, campaigns; S1.5b: the Gantt and calendar) and a minimal campaign now *(user decisions)*.
- **Rules:** L-11, L-12, D-1 to D-7, D-9, D-10. D-8 (time) belongs to S1.6.
- **Context documents:** DOMAIN_MODEL (Delivery), USER_ROLES §6 (scope P), ADR-0029 (hierarchical scopes), ADR-0032 (approvals engine).

## Context

Projects are where commercial agreements turn into work. Three things cut across contexts:

- **Scope P** ("assigned projects") is a scope of other contexts' records: clients, agreements, change orders and profiles.
- **Quality and review approvals** need the shared engine.
- **Staffing** needs a list of people that the people directory (P-scoped for project managers) and the CRM assignee list (sales only) do not provide.

## Decision

1. **A `delivery` context** with the usual layers (api, application, infrastructure, domain) and import contracts:
   - the domain is pure Python;
   - the API never reaches persistence;
   - other contexts are reached only through their public interfaces;
   - no upstream context depends on delivery.
2. **Scope P is defined by delivery**, the only context that knows project membership. The policy's scope registry now accepts a **model label** (`"crm.company"`), so delivery registers P for other contexts' models without importing their persistence. **Each (model, scope) pair has exactly one owner**: a second registration raises, so app load order can never silently replace a rule. People no longer registers P for profiles.
   - **Projects:** P covers the projects one manages or is a member of.
   - **Tasks:** P covers the tasks of those projects.
   - **Clients, agreements and change orders:** P covers those of one's projects.
   - **Profiles:** P covers oneself and the colleagues on one's projects.
   - **Pay and leave:** P stays oneself.
3. **The quality approval of a task (D-5) and the internal review of a deliverable (D-6) are engine requests** (`task_quality`, `deliverable_review`):
   - The default chain is `permission:delivery.tasks:assign`, narrowed by the subject's `can_decide`: the project's manager, a leader above the person who did the work, or an organization-wide assigner.
   - The person who did the work is excluded.
   - "Done" is reachable only through the approval.
   - A deliverable review needs a comment either way. Requested changes open the next version and put the linked task back in progress.
   - A database constraint refuses a version reviewed by its own submitter.
4. **Who administers a project (D-9) is a relation, not a role alone.** The administrative routes require `delivery.projects:manage`. Within that permission, only the project's manager or someone managing projects at A, D, T or C scope over it may act. A project's manager must hold `delivery.projects:manage` at some scope.
5. **Staffing:** `GET /delivery/people` lists the people one may put on projects or tasks:
   - everyone, for people who manage projects or assign organization-wide;
   - otherwise oneself and the people of the units one leads.
   D-1 and D-9 still decide every assignment.
6. **Templates** are JSON documents (phases, tasks with day offsets, durations, estimates and roles; milestones). They are instantiated into real rows when a project is created, so editing a template never changes running projects.

## Consequences

- Scope P is one consistent rule, and the policy matrix tests it for every role.
- Adding scope rules for another context's model needs no import contract exceptions.
- Duplicate scope registrations now fail at start-up. This is safer, but a context must not register a scope another context owns.
- Project managers need a client relation (P) before they can see a client. Billable projects are usually created by account managers, operations or the Owner. Project managers can create internal projects and staff their own.
