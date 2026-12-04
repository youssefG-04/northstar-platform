# ADR-0035: Bookings and the resource schedule

- **Status:** Accepted (4 Dec 2026, with slice S1.6b, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** N-11, N-12.
- **Context documents:** DOMAIN_MODEL §3.7; USER_ROLES §6 (`resourcing.schedule`); SCREEN_SPECIFICATIONS S-40; FRONTEND_COMPONENT_SPECIFICATION §2.9; BUSINESS_WORKFLOW_MAP 2.3; ADR-0034.

## Decision

1. **A booking is planned minutes in one week**, for a person or a job role nobody fills yet, on a project or a deal. Database checks keep exactly one of each. Booking several weeks creates one row per week, so moving or splitting a week never touches the others.
2. **Confirmed and tentative work are never added together (N-11).** Every total has the two figures side by side. Work on a deal is always tentative (also a database check). Once the deal is won, its bookings move to a project of the same client and become confirmed.
3. **Capacity comes from people, net of approved leave (N-12).** People answers for many people and weeks with a fixed number of queries, using the same leave rule as one person's capacity; a test compares the two. Work that only fits by using someone's leave needs a reason, which is audited. Going over capacity without leave is allowed and shown.
4. **Who books whom** follows the scope of `resourcing.schedule:manage`:
   - A: everyone;
   - T and D: people placed below a unit one leads;
   - P: the team of a project one manages, on that project only.

   A refusal is a field error (422), never a hidden success. Bookings outside one's scope answer 404.
5. **A person's totals include all their work; names do not.** A project manager sees that someone is at 32 of 40 hours, not which other projects take the time. A deal's name appears only to people who may see the deal.
6. **Past weeks are history.** Their bookings no longer change, so plan and actual time can be compared later.
7. **Events keep the plan honest.**
   - A lost deal or a closed project frees its bookings from next week on (audited).
   - Approved leave that overbooks someone alerts the managers of that work. The alert names the person and the week, never the leave.

## Consequences

- Analytics (S1.10) can compare booked, logged and available minutes per person and week.
- The capacity check on proposals (R3) can read the same figures.
- The schedule draws every person in reach. Row virtualization comes with the volume tests in S1.13.
