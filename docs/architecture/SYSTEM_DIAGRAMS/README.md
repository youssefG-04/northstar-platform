# System diagrams

All diagrams are Mermaid, so they render on GitHub and in most Markdown viewers. They are C4-style: context → containers → components, then deployment and key sequences.

| # | Diagram | Shows |
| --- | --- | --- |
| 01 | [System context](01-system-context.md) | Users and external systems |
| 02 | [Containers](02-containers.md) | Deployable units inside one cell |
| 03 | [Backend components](03-backend-components.md) | Bounded-context modules and allowed dependencies |
| 04 | [Deployment: cell](04-deployment-cell.md) | AWS topology per jurisdiction, plus the global directory |
| 05 | [Sequence: request with tenant context](05-sequence-request-tenant-context.md) | Authentication → row-level security context → policy → outbox |
| 06 | [Sequence: issue invoice and e-invoicing](06-sequence-invoice-einvoice.md) | Numbering, immutability, provider submission |
| 07 | [Sequence: AI proposal](07-sequence-ai-proposal.md) | Scoped tools, dry run, human confirmation |
| 08 | [Personal-data flows and residency](08-data-flows-residency.md) | What leaves a cell, and under which control |

The product-level context map and entity model are in [../../product/DOMAIN_MODEL.md](../../product/DOMAIN_MODEL.md).
