# ADR-0037: Payments and credit notes

- **Status:** Accepted (4 Dec 2026, with slice S1.7b, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** L-14, N-9, SOD-5.
- **Context documents:** DOMAIN_MODEL; SCREEN_SPECIFICATIONS S-52 and S-53; ADR-0036.

## Decision

1. **What is owed is calculated:** the invoice's total, less allocated payments and credit notes. The issued invoice itself never changes (L-13).
2. **A payment settles one or more invoices** of the same client, company and currency. The rest stays as the client's credit and can be allocated later.
3. **L-14 is enforced twice.** The application locks the invoices before checking their balance, and database triggers refuse anything above it. A payment's reference is unique per client, so one transfer is recorded once.
4. **Payments are cancelled, never deleted,** with a reason. Their invoices become owed again.
5. **A credit note is final when created,** by someone who may issue them (SOD-5). It names the lines and amounts it takes back, and never exceeds what is still owed (N-9). To credit a paid invoice, free the payment first.
6. **Crediting a whole untouched invoice can put its work back.** The next run then bills it again: the usual way to correct a wrong invoice.
7. **Reminders are sent by a person,** with the amount still owed. Automatic ones come with automations (S1.11).

## Consequences

- E-invoicing (S1.8) submits credit notes with their invoice's reference.
- Amounts in different currencies are never added up. Each client has one row per currency.
