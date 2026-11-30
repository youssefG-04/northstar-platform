# 05 — Request with tenant context (proven in the Gate 4 spikes)

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser
  participant API as API middleware
  participant POL as Policy module
  participant SVC as Application service
  participant DB as PostgreSQL as ns_app
  B->>API: PATCH /api/v1/tasks/ID with cookie, CSRF, If-Match
  API->>API: authenticate session, resolve bound membership
  API->>DB: BEGIN
  API->>DB: SELECT set_config app.org_id, org, true
  API->>SVC: UpdateTask command
  SVC->>POL: can, sod_check, scope check
  POL-->>SVC: allowed
  SVC->>DB: SELECT ... FOR UPDATE, row-level security applies
  SVC->>DB: UPDATE, version bump, composite FKs checked
  SVC->>DB: INSERT outbox event and audit event
  API->>DB: COMMIT, tenant setting cleared
  API-->>B: 200 with new ETag and masked fields
  Note over DB: No context means 0 rows (S1.1). Session-level SET is banned (S1.10).
```
