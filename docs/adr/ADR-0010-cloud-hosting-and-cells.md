# ADR-0010: Cloud hosting on AWS, with regional cells

- **Status:** Accepted (Gate 4 proposal). **Depends on the legal opinion** for Egypt.

## Context

The facts behind this decision are in TECHNOLOGY_STACK_EVALUATION §5.1:

- No hyperscaler region exists in Egypt.
- Egypt's PDPL requires a licence for cross-border transfers, with enforcement from about November 2026.
- The AWS Saudi region is targeted for December 2026.
- Claude on Bedrock in the UAE uses cross-region inference.

## Decision

1. **Primary cloud: AWS.** Compute is ECS on Fargate. We also use RDS PostgreSQL, S3, SQS, ElastiCache (Valkey), KMS, Secrets Manager, CloudFront with WAF, and SES.
2. **Cells:**

   | Cell | Region | Serves | Timing |
   | --- | --- | --- | --- |
   | `mena-1` | UAE, `me-central-1` | First cell, for Egyptian and other MENA tenants | Opens **only after** Egyptian counsel confirms the lawful transfer route: a PDPC transfer licence, or a qualifying exception. The licence is held by us as processor and/or by tenants as controllers |
   | `ksa-1` | AWS Saudi region | Saudi tenants (R2) | When the region is generally available and the required services (RDS, ECS, S3, SQS, KMS) are confirmed there |
   | `eu-1` | EU region | International tenants | When needed |
   | `eg-1` (contingency) | Egypt (Huawei Cloud Cairo or a licensed local provider), same containers via OpenTofu modules | Egyptian tenants | Only if the law or customers require in-country hosting |

3. **Infrastructure as code:** OpenTofu/Terraform modules per cell; there are no manual console changes in production.
4. **Environments:** each cell has `dev`, `staging` and `prod`, with a per-developer preview environment for the frontend. Production data is never copied to lower environments.
5. **Network:** private subnets for the app and data; VPC endpoints for AWS services; no public database endpoints.

## Alternatives considered

| Option | Assessment |
| --- | --- |
| Google Cloud (Dammam is available now) | A strong alternative if the AWS Saudi region slips. Keep the modules portable |
| Azure | Viable; lower regional hiring familiarity |
| Kubernetes | Deferred (TECHNOLOGY_STACK_EVALUATION §5.3) |

## Consequences

- Residency is handled by deployment topology, not by code branches.
- The cost is per-cell fixed overhead.
- **Open risk:** if Egyptian counsel advises in-country hosting, the `eg-1` cell becomes the R1 pilot target. That adds operational work, but no code change.
