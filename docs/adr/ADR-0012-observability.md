# ADR-0012: Observability

- **Status:** Accepted (Gate 4 proposal)

## Decision

- **Signals:** OpenTelemetry instrumentation for traces, metrics and logs in the API, workers and frontend (web vitals and errors), exported to a managed backend. Sentry for errors, with personal-data scrubbing.
- **Logging rules:** logs are structured JSON. **No personal data, no secrets and no request bodies.** Tenant and membership IDs appear as opaque IDs. The legacy deliberately disabled request logs for privacy; we keep that intent while gaining observability.
- **Metrics:**
  - SLO dashboards per cell: availability, p95 latency, job lag, dead-letter queue depth, e-invoice acceptance rate, and connector sync freshness.
  - Usage metrics per tenant for entitlements (FR-TEN-03).
- **Security event log:** separate from application logs and retained longer (FR-AUD-02).
- **Alerting:** on-call alerts for SLO burn and security events. A public status page.

## Consequences

Incidents can be diagnosed without exposing customer data. The cost is the managed telemetry spend, controlled by sampling.
