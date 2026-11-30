# 03 — Backend components (bounded-context modules)

Arrows mean "calls the public application API of", or "consumes the events of" (dotted). The kernel is used by every module. Nothing may call a module's infrastructure or models directly (ADR-0002; import-linter in CI).

```mermaid
flowchart TB
  subgraph Kernel["kernel: tenancy context, policy, outbox, idempotency, audit writer, money, clock, errors"]
  end
  iam["iam"] --> tenancy["tenancy"]
  people["people"] --> iam
  crm["crm"] --> iam
  commercial["commercial"] --> crm
  delivery["delivery"] --> commercial
  resourcing["resourcing"] --> delivery
  resourcing --> people
  finance["finance"] --> commercial
  finance --> resourcing
  results["results"] --> crm
  portal["portal"] --> delivery
  portal --> finance
  portal --> results
  analytics["analytics read models"]
  delivery -. events .-> analytics
  resourcing -. events .-> analytics
  finance -. events .-> analytics
  results -. events .-> analytics
  approvals["approvals"]
  people --> approvals
  resourcing --> approvals
  finance --> approvals
  commercial --> approvals
  ai["automation_ai<br/>tool registry, agent, proposals"] --> crm & commercial & delivery & resourcing & finance & people & results
  integ["integrations<br/>e-invoice, connectors, accounting, calendar"]
  finance --> integ
  results --> integ
  files["files"]
  collab["collab: comments, notifications"]
```
