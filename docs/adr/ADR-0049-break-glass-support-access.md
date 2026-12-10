# ADR-0049: Break-glass support access

- **Status:** Accepted (10 Dec 2026, with slice S1.12 part 3, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** FR-IAM-06 ("tenant sees every support read in its audit log"); SOD-7 ("tenant-approved, time-boxed (≤ 72 h), read-only by default, scoped; every read audited and visible"); ST-OPS-01; N-23 (step-up for break-glass approval); TM-23 and AC-10; journey J15; screen S-75; API_SPECIFICATION (`/support-access-requests`, approve, revoke).
- **Context documents:**
  - MULTI_TENANCY_DESIGN §2.5 (support access is a temporary membership, read-only, through the same row-level-security path; no human uses a `BYPASSRLS` role);
  - USER_ROLES_AND_PERMISSIONS (the Platform Operator lives outside tenants).

## Decision

1. **Operators are marked, and that opens nothing.** A Northstar staff identity is marked as an operator by hand (`manage.py support_operator`). Being one gives no access to any organization.
2. **The operator asks one organization**, with a reason (10 to 500 characters) and a duration of 1 to 72 hours (`manage.py request_support_access`). An operator who is already a member of the organization is refused, and so is a second open request. Every Owner is told, in the app and by e-mail in their language.
3. **An Owner decides, in Settings, Administration.** Approving needs a sign-in in the last 5 minutes (step-up); declining does not. The access starts at approval and ends after the hours asked for. Only holders of `iam.privileged_grants:manage` (the Owners) see, approve, decline or end requests.
4. **The access is a support membership.** On approval the operator gets a membership of type `support`, or their earlier one is opened again with a new authorization version. They sign in as anyone does, with MFA required, and choose the organization. Row-level security applies exactly as for staff. The membership:
   - takes no seat and is in no staff list;
   - holds fixed grants: read at organization scope for every capability except compensation, evaluations, the audit log, the export and the AI assistant;
   - holds no role and no sensitive class, so pay, personal, health, performance and cost data stay closed.
5. **Read-only by construction.** The session refuses every request that is not a read with `policy.forbidden`, at the middleware, before any handler. Two writes stay possible: choosing another organization and the person's own language. A refused write is logged to the security log (the request's transaction rolls back with the refusal).
6. **Every read is listed.** Each read that returns data is an audit event (`support.read`) of the organization, with the operator as actor and the path and query read. Administration shows the count for each access and the pages read.
7. **Ending.** The Owner can end the access at any time; the membership closes and its sessions end on their next request. At its end time every request is refused at once; a daily job (`iam.end_support_access`) closes the membership and records the end. Requesting, approving, declining, revoking and ending are each audited.
8. **The operator sees that the session is support access.** Every page of the staff app shows a banner: read-only, until when, and that every page is listed for the Owners.

## Consequences

- The Django admin stays the operator back office with no tenant data (ADR-0003); support reads go through the product, under row-level security, as the operator's own membership.
- Reads that end in an error (403, 404) return no data and are not listed; they are in the request logs.
- The security event log (FR-AUD-02) does not exist yet; until it does, refused writes go to the `northstar.security` logger.
- Requesting from a back-office screen, instead of a command, can come with the operator console.
