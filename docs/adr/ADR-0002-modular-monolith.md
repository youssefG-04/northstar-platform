# ADR-0002: Modular monolith first

- **Status:** Accepted (Gate 4 proposal)

## Context

The product has 17 bounded contexts (see DOMAIN_MODEL). It is built by a team of about 6–8 engineers, and it has strong cross-context transactional needs. For example:

- applying a change order updates the agreement version, the budget and the billing schedule;
- approving a timesheet affects billing and retainer burn.

The brief warns against premature microservices.

## Decision

We build **one deployable backend application** made of modules, one per bounded context. Boundaries are enforced in four ways:

- Each module exposes only a public **application-service API** (commands and queries) and **domain events**. Other modules may not import a module's internals or models.
- An import-linter or architecture test fails CI when a boundary is crossed.
- Each module owns its database tables. Other modules read them only through its query API or through read models.
- Cross-module side effects go through domain events, delivered via a transactional outbox (ADR-0007).

**Separate deployables** run from the same codebase: the API, workers, the scheduler, and the PDF and AI workers. This lets them scale separately without splitting the domain.

## Alternatives considered

- **Microservices per context:** more distributed transactions, isolation surfaces and operational cost, for no current benefit.
- **Unstructured monolith (the legacy):** coupling made change expensive (TD-12).

## Consequences

- One database transaction can span a command where an invariant requires it.
- A module can be extracted later because its boundary already exists.

## Revisit triggers

- A context needs independent scaling or release cadence that separate deployables cannot provide.
- A team grows beyond about 25 engineers.
