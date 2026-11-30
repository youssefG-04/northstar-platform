# ADR-0007: Background jobs, scheduling and domain events

- **Status:** Accepted (Gate 4 proposal)

## Context

The workload includes invoice runs, e-invoice submissions, connector syncs, PDF rendering, AI calls, notifications, automations and data exports. The legacy used an in-process daemon thread, which breaks when scaled out (TD-09). Cross-module effects must not be lost when a transaction commits (ADR-0002).

## Decision

**Jobs:** Celery workers, with **Amazon SQS** as the broker in deployed environments and ElasticMQ or LocalStack locally.

- Separate queues by class: `default`, `billing`, `einvoice`, `sync`, `ai`, `pdf`, `export`.
- Tasks are idempotent. Each takes an idempotency key, and the result is recorded.

**Domain events:** a **transactional outbox**.

- Events are written to an `outbox` table in the same database transaction as the state change.
- A relay publishes them to consumers: Celery tasks, webhooks and read-model updaters.
- Delivery is at least once. Consumers deduplicate on the event ID.

**Scheduling:** time-based triggers (reminders, period close, metric syncs) come from **EventBridge Scheduler** or Celery Beat, run as a single instance. Every scheduled job is idempotent per tenant and period.

**Retries and dead letters:** retries use exponential backoff with a cap. Failed messages go to a dead-letter queue, which is monitored and alerted.

**Tenant context:** every job payload carries `organization_id`. The worker sets the database tenant context before any query (ADR-0006).

## Alternatives considered

| Option | Assessment |
| --- | --- |
| Procrastinate (PostgreSQL-based) | Transactional enqueue with no extra infrastructure. Runner-up: smaller ecosystem |
| Dramatiq, RQ | Smaller ecosystems |
| Kafka | Unjustified operational load at our scale |
| Redis/Valkey as broker | Durability concerns for financial jobs |

## Consequences

- Reliable asynchronous work, at the cost of the outbox relay and queue monitoring.
- Celery's remote-control features are limited on SQS. That is acceptable.
