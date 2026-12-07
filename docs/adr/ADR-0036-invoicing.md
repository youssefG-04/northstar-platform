# ADR-0036: Invoice runs and invoices

- **Status:** Accepted (4 Dec 2026, with slice S1.7a, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** L-13, N-1, N-5, N-6, N-7, SOD-5.
- **Context documents:** DOMAIN_MODEL; SCREEN_SPECIFICATIONS S-50 and S-51; ADR-0030 (PDFs); ADR-0034 (time keeps the rates of its day).

## Decision

1. **`billing` is the most downstream context.** It reads agreements, time, projects and tax codes through their application layers. None of them knows about invoices.
2. **What was billed is marked at its source.** A schedule item or time entry keeps a `billed_ref`. A run marks a source only if nothing has marked it yet, so two runs at the same moment cannot bill it twice. Removing a line from a draft, or discarding the draft, frees the source again.
3. **One draft per agreement and run,** holding everything due and not yet billed:

   | Source | Amount | When |
   | --- | --- | --- |
   | Billing schedule (fixed fees, instalments, change orders) | includes tax, as agreed | on its due date |
   | Retainer fee | before tax | when the period begins; a last, shorter period is charged by its days |
   | Hours above the allowance | before tax | when the period is over and its time is decided |
   | Approved billable time | before tax, at the rate kept with the entry | once approved |

4. **What cannot be billed is reported, never guessed:** unapproved time, time without a rate, another currency, overage without terms (N-1), an agreement that has ended.
5. **Tax is rounded per line (N-6).** The invoice's totals are the sum of its lines. Amounts agreed including tax keep their exact total.
6. **Issuing fixes everything.** Number, rates, parties, dates, and the exchange rate with its source and date (N-7) are stored. Database triggers refuse later changes to the invoice and its lines (L-13). Corrections need a credit note.
7. **Numbers have no gaps (N-5).** The number is taken under a row lock in the transaction that issues the invoice.
8. **Large invoices need a second person (SOD-5).** Above the organization's threshold, whoever last edited the draft cannot issue it alone. They can ask for approval in the approvals inbox.
9. **Runs are synchronous.** 200 agreements take under a second (the target is 60 seconds), so a background job would only add waiting and failure states.
10. **Clients get a link, not an attachment.** The e-mail link opens the stored PDF for 90 days. Sending again replaces the link.

## Corrections to agreements (S1.4)

Billing exposed three mistakes in how change orders updated the billing schedule. All are fixed and tested:
- items were copied under new identities, so billed work would have become due again;
- the item added by a change order left out VAT;
- a smaller scope did not shorten the schedule. It now does, and is refused when the amount was already invoiced.

## Consequences

- Approved weeks holding invoiced time cannot be reopened.
- Payments and credit notes (S1.7b) are kept beside the invoice. What is still owed is calculated from them, so the invoice itself stays frozen.
- E-invoicing (S1.8) submits the stored figures and parties.
