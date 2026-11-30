# ADR-0019: API style — REST with OpenAPI

- **Status:** Accepted (Gate 4 proposal)

## Decision

- **Design:** resource-oriented REST with JSON, versioned under `/api/v1`, with an OpenAPI 3 contract generated from the Django Ninja schemas. The TypeScript client is generated in CI and checked for drift.
- **Conventions:**
  - Cursor pagination on every list.
  - Filtering and sorting through allowlisted parameters.
  - `Idempotency-Key` header on POSTs that create financial documents.
  - Errors follow RFC 9457 (Problem Details), with stable error codes and localized messages.
  - ETags for optimistic concurrency on editable records.
- **Commands with business meaning** are explicit endpoints, for example `POST /invoices/{id}/issue` and `POST /timesheets/{id}/approve`, rather than status PATCHes. This mirrors the state machines (TD-16).
- **Public API:** the same contract, with API tokens and per-token rate limits. **Webhooks** for domain events, signed with HMAC and with retries (FR-INT-01).
- **Portal API:** a separate, narrower route set with schema allowlists, so internal fields cannot leak through it (SOD-8).

## Alternatives considered

GraphQL: authorization per field and per record, caching and rate limiting are harder, and there is no client need yet. tRPC requires a TypeScript backend.
