# 04 — Deployment: one cell per jurisdiction

```mermaid
flowchart TB
  subgraph Global["Global vendor layer"]
    dirsvc["Tenant directory<br/>tenant to cell, plan, status"]
    signup["Sign-up and onboarding router"]
    status["Status page"]
  end
  subgraph Cell["Cell, e.g. mena-1 in me-central-1"]
    subgraph Edge
      cf["CloudFront + WAF<br/>SPA assets and API"]
    end
    subgraph VPC["VPC across 3 AZs"]
      subgraph Private["Private subnets"]
        ecsapi["ECS Fargate: API x N"]
        ecsw["ECS Fargate: workers per queue"]
        ecsr["ECS Fargate: outbox relay"]
        rds[("RDS PostgreSQL Multi-AZ")]
        cache[("ElastiCache Valkey")]
      end
      egress["Egress proxy with allowlist"]
      vpce["VPC endpoints: S3, SQS, KMS, Secrets"]
    end
    s3b[("S3 bucket, SSE-KMS")]
    q[["SQS + DLQ"]]
    kms["KMS keys"]
    sm["Secrets Manager"]
    eb["EventBridge Scheduler"]
  end
  cf --> ecsapi
  ecsapi --> rds
  ecsapi --> cache
  ecsw --> rds
  ecsr --> rds
  ecsr --> q
  eb --> q
  q --> ecsw
  ecsapi --> vpce
  ecsw --> vpce
  vpce --> s3b
  vpce --> kms
  vpce --> sm
  ecsw --> egress
  signup --> dirsvc
```

Cells in plan:

| Cell | Region | When |
| --- | --- | --- |
| `mena-1` | UAE | Pending the Egyptian legal opinion |
| `ksa-1` | AWS Saudi region | When generally available |
| `eu-1` | EU | As needed |
| `eg-1` | Egypt, on Huawei Cloud Cairo or a licensed local provider | Contingency; same container images through OpenTofu modules |
