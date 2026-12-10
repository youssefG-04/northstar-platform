# ADR-0047: Subscription and entitlements

- **Status:** Accepted (10 Dec 2026, with slice S1.12 part 1, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** FR-TEN-03 ("disabled feature returns an explicit 'not in plan' error, never partial data"); API_SPECIFICATION §4 (`entitlement.not_in_plan`, `entitlement.limit_reached`); screen S-75.
- **Context documents:**
  - the acceleration plan approved on 7 Dec 2026: plans are set by hand for the pilots, self-service subscriptions and their online payment move to R2;
  - PRODUCT_ROADMAP: pricing and the value metric are decided at the R1 pilot review;
  - DOMAIN_MODEL (Subscription: plan, seats, entitlements, usage counters).

## Decision

1. **One plan in R1, "pilot", with everything:** the AI assistant, the client portal, 25 seats and 50 GB of storage. The platform operator may narrow or widen it for one organization (`manage.py set_plan`): seats, storage, a feature left out, trial or active, an end date. Every change is audited. No prices and no payment: those come with the plans sold after the pilot.
2. **What a plan can leave out:** the AI assistant and the client portal. Everything else is in every plan. Egyptian e-invoicing is a legal duty, so no plan leaves it out.
3. **What a plan limits:**
   - seats: active staff and contractors, and their open invitations. Client users are free;
   - storage: the bytes of the organization's files.
   An invitation, a reactivation or an upload that would pass the limit is refused with `entitlement.limit_reached`, naming the limit. Nothing already there is removed.
4. **Enforced at the API, through the kernel.** `kernel/entitlements.py` asks two questions: is a feature in the plan, and is there room for more. The subscription context answers them; it registers itself when the app starts. So iam, files and portal ask without depending on it, and an import contract keeps every context off it. The policy decorators take a `feature`:
   - every client-portal route needs the portal;
   - the staff portal routes need it (brand, portal users, sending work to the client), except removing a client's access;
   - every AI route needs AI, except forgetting one's own conversation.
5. **The tenant sees the plan.** `/me` lists the features the plan includes, so screens hide the rest. Settings, Administration shows the plan, its status and end date, what it includes, and seats and storage used.

## Consequences

- The AI's monthly allowance (40 questions per person) stays an AI setting. It becomes part of the plan when plans are priced.
- Connector usage has nothing to count until integrations arrive (R2).
- Suspending or closing an organization stays a manual operation in R1, as approved on 7 Dec 2026.
