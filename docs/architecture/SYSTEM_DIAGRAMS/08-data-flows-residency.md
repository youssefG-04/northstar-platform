# 08 — Personal-data flows and residency controls

```mermaid
flowchart LR
  subgraph Cell["Tenant's cell (jurisdiction)"]
    db[("Business data<br/>PostgreSQL")]
    files[("Files S3")]
    bk[("Backups<br/>same jurisdiction")]
  end
  db --> bk
  files --> bk
  db -- "opt-in, minimized" --> ai["AI provider<br/>may process cross-region"]
  db -- "invoice data required by law" --> einv["E-invoicing provider then tax authority"]
  db -- "OAuth tokens and metrics" --> conn["Connector partner"]
  db -- "recipient and message" --> mail["Email provider"]
  db -- "error metadata, no personal data" --> obs["Error tracking and telemetry"]
  db -- "sync of financial docs" --> acc["Accounting app chosen by tenant"]
```

| Flow | Legal and contractual control | Product control |
| --- | --- | --- |
| AI | Data processing agreement with no training; transfer basis per country (Egypt licence or exception; Saudi risk assessment) | Off by default; Owner opt-in with disclosure; minimization; `COMP` and `HLTH` excluded |
| E-invoicing | Legal obligation; accredited provider data processing agreement | Only invoice fields |
| Connectors | Partner data processing agreement; processing location reviewed | Metrics only; no staff personal data |
| Email | Provider data processing agreement | Minimal content; links to the app for details |
| Observability | Data processing agreement; no personal data by design | Scrubbing; IDs only |
| Accounting | Tenant-chosen; tenant is controller | Tenant authorizes each connection |
