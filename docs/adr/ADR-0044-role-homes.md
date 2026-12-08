# ADR-0044: Role homes

- **Status:** Accepted (8 Dec 2026, with slice S1.10b part 1, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** FR-ANA-05; L-15, N-17; screens S-03 (owner) and S-09 (finance), then the other six homes.
- **Context documents:** ADR-0041 (analytics read models); ADR-0014 (authorization policy layer); PRODUCT_REQUIREMENTS FR-ANA-05; screen specifications S-03…S-10.

## Decision

1. **One page, `/` (the screen specification's `/home`), shows the home for a person's role.** The API (`GET /api/v1/home`) returns one home at a time, with the list of homes the person may open. The default home comes from the person's role template; a custom role gets the first home its permissions allow.
2. **Which homes a person may open follows their permissions, not their role's name.** For example, the owner home needs agency-wide `finance.cost:read`, and the finance home needs agency-wide invoices or payments. Asking for a home one may not open returns one's own home; someone with none gets an empty state.
3. **Every figure is the figure of the report it comes from.** Revenue and margin come from Insights' read models; cash, receivables and ageing from billing; the pipeline from CRM; capacity from resourcing. A home adds no arithmetic of its own, so its numbers and the records behind them always agree. Each tile links to those records.
4. **A figure one may not see is "restricted", never left out or shown as zero.** A figure that cannot be worked out is unavailable, with its reasons (L-15, N-17). The clients-by-margin list names clients whose margin is unknown, and says why, instead of drawing them at zero.
5. **Periods are whole months, compared with the same number of months before or a year earlier, or with nothing.** Figures that describe today (receivables, overdue, pipeline) say "as of today" and are never compared.
6. **Money is shown in EGP.** An amount with no exchange rate to EGP makes the figure unavailable (N-17), not smaller.
7. **"Needs your attention" lists only what needs someone,** with a count and a link. Nothing at zero is shown.
8. **Homes are added one by one.** Part 1 has the owner and finance homes; part 2 the operations, project manager and account manager homes; part 3 the sales and HR homes and My work, which everyone on the staff may open. The project and account homes cover only the projects and clients in the person's scope. A home is offered only once it is built (`BUILT`), so nobody is sent to an empty one.

## Development aid: a fixed "now" for browser tests

The browser tests compare screenshots of homes whose figures depend on today's date. The development settings accept an `X-NS-Fixed-Now` header that sets the server's clock for one request, only when `NS_ALLOW_FIXED_NOW=1`. Only the browser-test stack sets it. The header needs a full time with an offset; anything else gets 400. Production and test settings never load the middleware.

## Consequences

- Timesheet compliance counts the people expected to work last week from their work schedule and leave. It does not use `PersonWeek`, which has no past rows for people who have since left.
- New queries in other contexts' application modules serve the homes (payments received, e-invoices rejected, open opportunities' values, timesheets handed in and waiting, expenses waiting). Analytics still reads other contexts only through their application modules (import contracts).
- OpenAPI component names must be unique across the whole API. A schema with the same name in two contexts silently replaced the other one. A test now fails on duplicates.
