# 02 — Containers (one cell)

```mermaid
flowchart LR
  subgraph Clients
    sspa["Staff SPA<br/>React/TS"]
    pspa["Portal SPA<br/>React/TS"]
    ext["API / MCP clients"]
  end
  cdn["CloudFront + WAF"]
  api["API service<br/>Django + Ninja, ASGI"]
  relay["Outbox relay"]
  sched["Scheduler<br/>EventBridge"]
  w1["Workers: billing, einvoice"]
  w2["Workers: sync, notify"]
  w3["Workers: ai, pdf, export"]
  pg[("PostgreSQL<br/>RLS, PITR")]
  vk[("Valkey<br/>cache, rate limits")]
  s3[("S3<br/>files, exports")]
  sqs[["SQS queues + DLQs"]]
  dir[("Global tenant directory")]
  sspa --> cdn
  pspa --> cdn
  ext --> cdn
  cdn --> api
  api --> pg
  api --> vk
  api --> s3
  api -. "login routing" .-> dir
  pg --> relay --> sqs
  sched --> sqs
  sqs --> w1 & w2 & w3
  w1 --> pg
  w2 --> pg
  w3 --> pg
  w3 --> s3
```
