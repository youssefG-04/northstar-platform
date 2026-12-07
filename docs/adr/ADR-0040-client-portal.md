# ADR-0040: The client portal

- **Status:** Accepted (7 Dec 2026, with slice S1.9, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** SOD-8, N-4, N-19.
- **Context documents:** ADR-0019 (API style: a separate, narrower portal API); FRONTEND_ARCHITECTURE §1 (the portal is its own site); PRODUCT_REQUIREMENTS FR-POR-01…03, FR-DEL-04.

## Decision

1. **The portal is its own site and bundle** (`frontend/apps/portal`, port 5174 in development). It shares the design system and the API client with the staff app, but not its screens or its messages. A check fails the build if a staff-only message key reaches the portal's JavaScript.
2. **The portal has its own API, under `/api/v1/portal`.** Its schemas are allowlists (`Portal*`), and a test fails if they grow a field that is not on the list (SOD-8). Only client memberships may call it, and client memberships may call nothing else beyond their own session: who they are, their language, signing out and leaving.
3. **A client user belongs to exactly one client company.** The portal finds it from the membership, never from the request, so one client cannot ask for another's items.
4. **Only what was sent reaches the client:** deliverables the agency sent for approval, proposals and change orders marked sent, invoices sent after issue, and comments marked "show to the client" (N-19: comments are internal by default). What a client writes, the client can read.
5. **A decision names the version the client read** (N-4). A deliverable's version cannot change while a request is waiting, a decision on another version is refused, and asking for changes opens the next version, which needs a new request.
6. **Any of the client's portal users may decide.** The decision records who decided. Asking for changes or declining needs a comment.
7. **Invited client users without a login claim the invitation:** the e-mailed link proves their address, so they only choose a name and a password. Someone who already has a login signs in and accepts instead.
8. **The agency's accent is made readable.** The server adjusts the colour until it has 4.5:1 contrast with the button text of each theme and with every surface links sit on (found by the accessibility checks of the portal's screenshots), and the portal uses the variant for the theme in use.
9. **The translation package is split.** `@northstar/i18n/core` holds the formatting and the provider; each app brings its own catalogue. The staff app downloads only the catalogue of the language in use (its first page went from 253 KB to 208 KB, under the 250 KB budget); the portal's catalogues are small and load with it.

## Consequences

- A field added to a portal schema must be added to the allowlist test on purpose.
- Portal pages that need data from a new context add an application-level function that takes the company, not an actor with broad scopes.
- R2 adds results, reports and file sharing to the portal (FR-POR-04, 05) on the same routes and checks.
