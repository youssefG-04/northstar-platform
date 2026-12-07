# ADR-0038: Expenses

- **Status:** Accepted (4 Dec 2026, with slice S1.7c, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** N-10, SOD-1.
- **Context documents:** SCREEN_SPECIFICATIONS S-54; ADR-0009 (files); ADR-0036 (invoicing).

## Decision

1. **Expenses are their own context.** Billing reads what is approved and marks what it billed, as it does with time.
2. **The approvals engine decides them,** so an organization can add steps by amount. Nobody approves their own expense (SOD-1), which the database also refuses.
3. **An expense needs its receipt, or the reason there is none.** The browser uploads the file straight to storage, and only the person who spent the money and those who may see the expense can open it.
4. **The client pays back the amount spent.** An approved expense marked for the client becomes one line of their next invoice, plus tax. It is billed once (N-10): discarding the draft frees it, and an issued invoice does not.
5. **What cannot be billed is reported by the invoice run:** expenses waiting for approval, and those in another currency than the agreement.

## Consequences

- The browser cannot read storage's answer to an upload without CORS rules on the bucket. The server checks what arrived instead, so the bucket needs none.
- Paying people back belongs to payroll (R2). Reading amounts from receipts comes with AI v1 (S1.11).
