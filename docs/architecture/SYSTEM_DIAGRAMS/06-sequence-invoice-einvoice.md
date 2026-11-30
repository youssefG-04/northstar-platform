# 06 — Issue an invoice and submit the e-invoice

```mermaid
sequenceDiagram
  autonumber
  participant F as Finance user
  participant API as API and Finance service
  participant DB as PostgreSQL
  participant Q as SQS einvoice queue
  participant W as E-invoice worker
  participant P as Accredited provider
  participant A as Tax authority ETA or ZATCA
  F->>API: POST /invoices/ID/issue with Idempotency-Key and If-Match
  API->>DB: lock numbering sequence FOR UPDATE, allocate number
  API->>DB: snapshot tax and FX, status issued, immutability trigger active
  API->>DB: outbox InvoiceIssued, audit event
  API-->>F: 202 issued, e-invoice pending, job id
  DB-->>Q: relay publishes InvoiceIssued
  Q->>W: submit job, idempotency key = invoice id + version
  W->>P: submit signed document
  P->>A: clearance
  A-->>P: accepted with UUID, or rejected with errors
  P-->>W: result via callback or poll
  W->>DB: einvoice_submissions updated, outbox EInvoiceAccepted or Rejected
  Note over F,W: A rejection opens a correction task. The invoice cannot become final. The fix is a credit note and a new invoice where the rules require it.
```
