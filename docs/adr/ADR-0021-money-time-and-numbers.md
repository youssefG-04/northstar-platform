# ADR-0021: Money, time and numbers

- **Status:** Accepted (Gate 4 proposal)

## Decision

- **Money:**
  - Amounts are integer minor units (`bigint`) plus an ISO 4217 currency code.
  - Computation uses `Decimal` with explicit rounding rules per tax regime.
  - Currencies are never mixed implicitly. Every amount in a document has the document's currency.
- **FX:**
  - Rates are stored with source and date.
  - The document snapshots the rate at issue.
  - Base-currency reporting keeps the original amounts (FR-FIN-07).
- **Tax:** per-line tax codes with rate history. Totals reconcile line by line to the minor unit (FR-FIN-01).
- **Time:**
  - `timestamptz` in UTC for instants.
  - `date` for business dates such as invoice dates and leave days.
  - The tenant or legal-entity timezone is applied at the edges.
  - Durations are stored in minutes (integer).
- **Numbering:** gap-free invoice numbers per legal entity and series, allocated inside the issuing transaction.

## Consequences

This removes the legacy's text dates, timezone ambiguity and hard-coded EGP (TD-14, TD-15).
