# ADR-0039: Egyptian e-invoicing

- **Status:** Accepted (4 Dec 2026, with slice S1.8, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** N-8.
- **Context documents:** ADR-0018 (partner for e-invoicing); sequence 06; the authority's [invoice v1.0](https://sdk.invoicing.eta.gov.eg/documents/invoice-v1-0/) and [validation rules](https://sdk.invoicing.eta.gov.eg/document-validation-rules/).

## Decision

1. **Northstar builds the authority's document; the accredited provider signs and submits it.** The provider sits behind one interface (`submit`, `status`), named by `NS_EINVOICE_PROVIDER`.
2. **Without a provider, finance registers documents by hand.** They download the document, register it with the authority and record its answer. Pilots can therefore start before the provider contract (X2) is signed.
3. **Every document issued while e-invoicing is on gets a submission in the same transaction.** A draft whose client lacks a tax number or address cannot be issued.
4. **N-8: a rejected submission stays rejected,** which the database also enforces. Correcting the client's address and submitting again makes a new submission, and a document has one live submission at a time. If the invoice itself is wrong, credit it and bill it again.
5. **An invoice goes to the client only once it is accepted,** and its PDF then shows the authority's number.
6. **Credit notes follow their invoice.** They are submitted when the authority has accepted it, and refer to it.
7. **The authority recalculates every amount with five decimals.** A line whose total was rounded is sent as one item at its agreed price, so the figures always agree.

## Consequences

- Choosing a provider means writing one adapter and running the 98% acceptance test in its sandbox. Until then, a test checks 500 varied documents against the authority's published equations.
- Saudi e-invoicing (ZATCA, R2) adds its own document format beside this one.
- The provider retries for days when it cannot be reached. Invoices then stay "not registered yet".
