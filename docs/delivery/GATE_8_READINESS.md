# Gate 8 readiness — begin incremental reconstruction

Reconstruction (product code in the new repository) starts only when every **blocking** item below is checked. Non-blocking items must have an owner and a date.

## Blocking

| # | Item | Status | Who |
| --- | --- | --- | --- |
| B1 | **Gate 7 approved:** implementation roadmap, team assumptions, pinned versions, slice order ([IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md)) | ☐ | You |
| B2 | **New repository location decided** (ADR-0022): host and organization (for example GitHub), repository name, visibility (private), who has admin rights. Claude can create a local repository and scaffold it; pushing to a remote needs your account and permission | ☐ | You |
| B3 | **Who builds:** the staffed team in §1 of the roadmap, or a reduced team with an extended calendar, or Claude-assisted slices reviewed by you. This decides the estimates | ☐ | You |
| B4 | Cloud accounts: an AWS organization with billing, or agreement to start with local and containerized development only, deferring S0.2 | ☐ | You |
| B5 | Issue tracker and Definition of Done adopted (ACCEPTANCE_CRITERIA §1) | ☐ | Product owner |

## Non-blocking (owner and date required)

| # | Item | Needed by |
| --- | --- | --- |
| N1 | Egyptian legal opinion commissioned | Week 26 |
| N2 | E-invoicing provider shortlist and contract | Week 18 |
| N3 | Odoo migration-scope decision | Week 20 |
| N4 | UX validation studies U1–U6 scheduled | Weeks 1–10 |
| N5 | Pilot agency recruitment | Week 26 |
| N6 | Fonts confirmed (type test) and RTL timeline direction (U3) | S0.5 |
| N7 | Delete the 76 unreferenced legacy upload files (housekeeping) | Any time |

## What happens in the first two weeks after Gate 8

1. Create the repository (B2). Scaffold the monorepo, pinned toolchain and CI with the first quality gates. Port the Semgrep rules, `check_catalogue.py` and the business-rule catalogue.
2. Port the Gate 4 spike into the tenancy kernel as **production code with tests R-1..R-5**. It is the first slice that proves the architecture in the real codebase.
3. Infrastructure (if B4 is approved): the AWS account structure, then dev and staging cells by OpenTofu.
4. Design system tokens package, with the contrast check and the palette validator in CI.
5. Iteration 1 demo: CI pipeline, isolation tests running, token package rendered in EN/AR × light/dark.
