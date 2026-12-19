# Execution log

The persistent record of where the build stands, so work can resume exactly after an interruption. It is updated at the end of every slice and before any planned stop.

**Mode (since 3 Dec 2026, user instruction):** continuous autonomous execution of the roadmap. Slices are validated, committed, pushed and documented, and the next slice starts at once. Work stops only for:
- a change to agreed scope or the business model;
- significant legal, financial, security, privacy or production-data risk;
- an irreversible action;
- a blocking external dependency.

**Status words:**
- **implemented:** the code exists;
- **tested:** its tests pass locally;
- **committed / pushed:** it is on `main` at GitHub;
- **deployed:** it runs in a hosted environment. Nothing is deployed: since 8 Dec 2026 Northstar stays local, with no cloud hosting (ADR-0043). "Runs locally" (`make dev`) replaces "deployed" until hosting is approved.

## Current position

| Item | State |
| --- | --- |
| Phase | R1, Pilot MVP |
| Slice in progress | **S1.13 Pilot hardening**: every part delivered (1 to 4, 5a to 5d-2) and every decision confirmed; what remains is people's (R1_ACCEPTANCE §4). **S1.14** (sign-in without two-factor) delivered on 19 Dec 2026 |
| Last pushed commit | S1.14, sign-in with e-mail and password only (`make gate` passed: backend 1,398, 79 import contracts, rule coverage 65 of 65, audit coverage, `iac-scan`, e2e 874 on macOS and on Linux with 218 skipped) |

## Slice status

| Slice | Status | Commit | Report |
| --- | --- | --- | --- |
| S0.1 Repository and CI | pushed | — | [S0.1](slices/S0.1.md) |
| S0.2 Infrastructure | **pushed; local part in use.** `make dev`, demo data and local backups run the product. The production code (OpenTofu, images, deploy pipeline) is on main, checked and not activated (ADR-0043): nothing is deployed, and the deploy workflow does nothing until `DEPLOY_ENABLED` is set | `5e6a97b`, S0.2 merge (this commit) | [local guide](../operations/LOCAL_DEVELOPMENT.md), [runbook](../operations/DEPLOYMENT_RUNBOOK.md) |
| S0.3 Tenancy kernel | pushed | — | [S0.3](slices/S0.3.md) |
| S0.4 Identity and policy | pushed | — | [S0.4](slices/S0.4.md) |
| S0.5 Frontend foundation | pushed | — | [S0.5](slices/S0.5.md) |
| S0.6 Spikes | pushed | — | [S0.6](slices/S0.6.md) |
| S0.7 Files and notifications | pushed | — | [S0.7](slices/S0.7.md) |
| S0.8 Proof slice | pushed | — | [S0.8](slices/S0.8.md) |
| S1.1 Organization and people | pushed | — | [S1.1](slices/S1.1.md) |
| S1.2 Leave and approvals | pushed | — | [S1.2](slices/S1.2.md) |
| S1.3 CRM | pushed | — | [S1.3](slices/S1.3.md) |
| S1.4 Commercial | pushed | — | [S1.4](slices/S1.4.md) |
| S1.5a Delivery: projects, tasks, deliverables, campaigns | pushed | `94496bc` | [S1.5a](slices/S1.5a.md) |
| S1.5b Delivery: Gantt and calendar | pushed | `90bd9ed` | [S1.5b](slices/S1.5b.md) |
| S1.6a Time entry and timesheets (D-8, N-3) | pushed | `a4b53cb` | [S1.6a](slices/S1.6a.md) |
| S1.6b Bookings and the resource scheduler (N-11) | pushed | `dc4c5f1` | [S1.6b](slices/S1.6b.md) |
| S1.7a Invoice runs and invoices (L-13, N-5..N-7, SOD-5) | pushed | `2262fcd` | [S1.7a](slices/S1.7a.md) |
| S1.7b Payments, credit notes, overdue (L-14, N-9) | pushed | `c5bf5d2` | [S1.7b](slices/S1.7b.md) |
| S1.7c Expenses (N-10) | pushed | `5e308c0` | [S1.7c](slices/S1.7c.md) |
| S1.8 Egypt e-invoicing | pushed; the provider's adapter and sandbox test wait for a provider contract (X2) | `b7b9cff` | [S1.8](slices/S1.8.md) |
| S1.9 Client portal v1 (SOD-8, N-4, N-19) | pushed | `d154003` | [S1.9](slices/S1.9.md) |
| CI speed-up (parallel backend tests, `make quick` / `make gate`) | pushed | `471bfc0` | [below](#ci-speed-up-7-dec-2026) |
| S1.10 Insights: profitability, burn, utilization (L-15, L-16, N-17) | pushed | (this commit) | [S1.10](slices/S1.10.md) |
| S1.10b Role dashboards (FR-ANA-05) | **pushed**: all eight homes (owner, finance, operations, project manager, account manager, sales, HR, My work) | `fb27e33`, `434c38d`, `0e7136f` | [S1.10b](slices/S1.10b.md) |
| S1.11 AI v1 and automations | **pushed**: parts 1 (the assistant), 2a (proposals), 2b (evaluation suite), 3 (receipt reading) and 4 (built-in automations); decisions 1 to 20 confirmed by the user on 10 Dec 2026 | `7f8a9ee`, `8794fb6`, `1ef132e`, `b3dafc4`, part 4 (this commit) | [S1.11](slices/S1.11.md) |
| S1.12 Tenant lifecycle and onboarding | **pushed**: parts 1 (subscription and entitlements), 2 (the organization's export), 3 (break-glass support access), 4 (the onboarding wizard and template packs), 5a (the legacy importer: the organization and its people), 5b (CRM and commercial records), 5c (delivery and time) and 5d (invoices, payments, billing schedules and the final reconciliation report) | `9fd8e12`, `ce1a531`, `60bec19`, `7af1a8d`, `6a008ed`, `e1502cf`, `96fe76c`, `0038ba5` | [S1.12](slices/S1.12.md) |
| S1.13 Pilot hardening | **in progress**: parts 1 (security acceptance), 2 (scans), 3a to 3c (performance), 4 (restore drill and runbooks), 5a (pilot rehearsal) and 5b (accessibility and localization review) pushed; 5c (release notes, acceptance pack), 5d-1 (J2 to J5 in Arabic) and 5d-2 (J7, J8, J9, J11, J14, J15 in Arabic) pushed; decisions 1 to 76 confirmed by the user (12 to 19 Dec 2026) | `909b6c8`, `615ef23`, `91d11e0`, `327ba6a`, `cd5cd72`, `0f5e701`, `b2305ee`, `04ad87c`, `db4a2bf`, `d5628da`, `a4aa03a` | [S1.13](slices/S1.13.md) |
| S1.14 Sign-in without two-factor | **pushed**: the product owner's request of 19 Dec 2026 (ADR-0058); decisions 77 to 82 confirmed by the user on 19 Dec 2026 | `6792cc1` | [S1.14](slices/S1.14.md) |
| S1.15 Demo agency | **on its branch** (`s1.15-demo-agency`), waiting for `make gate` on mains power before main: `make demo` builds an agency three months into Northstar; decisions 83 to 86 to be confirmed | — | [S1.15](slices/S1.15.md) |
| R2, R3 | planned (re-planned at the R1 review) | — | — |

## S1.6a result

`make ci` passed on 4 Dec 2026: 808 backend tests, 36 import contracts, 222 browser tests on macOS and 222 on Linux (12 skipped on each: journeys that change data run on desktop only).

## S1.6b result

`make ci` passed on 4 Dec 2026: 836 backend tests, 36 import contracts, 231 browser tests on macOS and 231 on Linux (13 skipped on each: journeys that change data run on desktop only).

## S1.7a result

`make ci` passed on 7 Dec 2026: 886 backend tests, 41 import contracts, 240 browser tests on macOS and 240 on Linux (14 skipped on each: journeys that change data run on desktop only), semgrep 0 findings. Two CI fixes on the way: the translation check learned the billing key families built at run time, and the invoice-freeze trigger in the billing migration is written as literal SQL (semgrep refuses SQL built from strings).

## S1.7b result

`make ci` passed on 7 Dec 2026: 911 backend tests, 41 import contracts, 240 browser tests on macOS and 240 on Linux (14 skipped on each), semgrep 0 findings. The payment limits in the billing migration are written as literal SQL (semgrep). The staff app's first download is 249.8 KB against its 250 KB budget, so S1.7c brings in loading only the catalogue of the language in use.

## S1.7c result

`make ci` passed on 7 Dec 2026: 932 backend tests, 45 import contracts, 249 browser tests on macOS and 249 on Linux (15 skipped on each), semgrep 0 findings. The staff app now downloads only the catalogue of the language in use: its first download went from 249.8 KB to 207.5 KB (budget 250 KB). Tests render with both catalogues through `@northstar/i18n/testing`.

## S1.8 result

`make ci` passed on 7 Dec 2026: 949 backend tests, 45 import contracts, 249 browser tests on macOS and 249 on Linux (15 skipped on each), semgrep 0 findings. Documents are registered by hand until an accredited provider is contracted (X2).

## S1.9 result

`make ci` passed on 7 Dec 2026: 1,006 backend tests, 49 import contracts, 298 browser tests on macOS and 298 on Linux (16 skipped on each), semgrep 0 findings, 56 of 56 business rules covered. The staff app's first download is 207.6 KB (budget 250 KB) and the portal's 135.2 KB (budget 150 KB), with no staff-only text in the portal. The agency's accent is adjusted against the portal's surfaces as well as white and black, which fixed contrast failures in the dark theme.

Known small issues, for hardening: on a phone in Arabic the portal header wraps the agency name and shortens the client's name; in the Arabic statement the minus sign shows to the left of the digits.

## S1.10 result

The full gate passed on 8 Dec 2026:
- 1,033 backend tests and 54 import contracts;
- 323 browser tests on macOS and 323 on Linux (17 skipped on each);
- the staff app's first download is 207.8 KB (budget 250 KB).

New baselines: Insights (profitability, budgets and retainers, utilization) in English and Arabic, light and dark, desktop and phone, on both platforms. The proposal builder's baselines changed on purpose. The seed now gives job roles a standard cost, so the builder shows the estimated margin.

Two gate runs failed before any browser test started: the e2e servers did not come up within 180 s. Both happened while the machine was overloaded, with the disk 95% full and another stream pulling container images. After scratch data was cleared, the servers started at once.

The billing journey is now marked slow, because it took 24 s of its 30 s on the Linux browser server. The Makefile's `.PHONY` line is fixed.

## Working method from S1.10 (approved 7 Dec 2026)

The acceleration plan was approved with five exceptions (see the roadmap scope below). From here on:

- Work happens in this repository on a branch per slice (no separate working copy). Up to two slices run in parallel in separate worktrees and are merged to `main` one at a time, each through the full `make ci`.
- While building, a fast loop runs the affected tests, lint and types; the full gate still runs before every push to `main`.
- R1 keeps all 8 role dashboards, AI agents that carry out actions (with preview, confirmation and audit), AI receipt reading, the role-template editor and the legacy import, and screenshots on both macOS and Linux. Self-service subscriptions and online payment of subscriptions move to R2; plans are set by hand for pilots. Pipeline forecast snapshots move to R2; closing a tenant is done by hand in R1 (export stays).

## CI speed-up (7 Dec 2026)

The backend tests run on 4 workers (pytest-xdist). Each worker has its own database, Valkey database and S3 bucket. The full suite went from 22–23 minutes to under 12 (1,006 tests in 11 min 43 s). `make quick` runs lint, types and the tests of one area while building. `make gate` runs `make ci` and then the Linux screenshots, once each. A second browser-test stack can run beside the first (`NS_E2E_SLOT=1`: its own ports and database), so two slices can be checked at the same time.

The full gate passed: 1,006 backend tests, 49 import contracts, 298 browser tests on macOS and 298 on Linux (16 skipped on each). The first Linux run had one timeout. The Delta billing journey took 36.6 s against a 30 s limit, while other builds ran on the machine; on its own it took 23.8 s (12.2 s on macOS). The Linux run then passed unchanged. The journey gets more time in S1.10.

Known issue, for hardening: the screenshot check allows 1% of pixels to differ. That let the sidebar's Expenses entry (S1.7c) pass without new baselines, so the sidebar in older baselines is out of date. S1.13 lowers the threshold for the shell, or masks it, and refreshes the baselines.

## Local only (8 Dec 2026, ADR-0043)

The user decided that Northstar stays on the Mac, with no cloud hosting costs. No AWS accounts, deployments or domains. The scope is unchanged.

`make setup` and `make dev` now run the whole product:
- the API, worker, outbox relay and scheduler (celery beat, which was missing locally until now);
- the staff app and the client portal.

`make demo` fills a separate demo database. `make demo-code` prints two-factor codes for the demo accounts. `make db-backup` and `make db-restore` copy and restore a local database.

All of it was checked on 8 Dec 2026:
- the services answered within 14 s;
- a manual run of the daily task ran all six jobs (three agencies × two jobs) without errors;
- a backup and restore of the demo database kept the data, the app role's grants and row-level security.

ADR-0043 lists every external paid service and its free local alternative. Things that genuinely need one: submitting real e-invoices (X2), e-mail to real inboxes, Claude-level AI quality, and access from outside this Mac.

## S0.2 production code checked (8 Dec 2026)

The production infrastructure code is now on main. It is kept, not activated: no AWS account, no deployment, no domain.

Checks before merging, all run locally in containers:
- `tofu fmt` and `tofu validate` on the three roots (bootstrap, staging, production), with provider lock files;
- actionlint on the workflows; hadolint on both Dockerfiles; shellcheck on the scripts;
- the backend image built, migrated a throwaway database, answered its health check as a non-root user, and started its worker, relay and beat processes;
- the staff and portal images built in both forms (files for a CDN, and nginx). nginx served deep links, cached hashed files for a year and `index.html` never, sent the security headers, and ran as non-root;
- the full gate.

Defects found and fixed:
- **A dependency cycle**: staging and production could not have been created. The load balancer waited for every bucket policy, and the app buckets' policies depend on CloudFront, which depends on the load balancer. The log bucket now has its own policy.
- **gunicorn 27 failed to create its control socket** in the read-only `/app`. It is turned off, because nothing uses it.
- Lint findings in the deploy workflow and the frontend Dockerfile.

Still open, for when hosting is approved: `SECURE_HSTS_PRELOAD` (a long-term commitment), the AWS accounts and domains (X4), and a staging deployment with the cloud restore drill.

## S1.10b part 1: owner and finance homes (8 Dec 2026)

`/` now opens the person's home (ADR-0044). Part 1 has the owner home (S-03) and the finance home (S-09); the other six follow in parts 2 and 3.

- Every figure is the figure of the report it comes from, and links to it. Restricted and unavailable figures say so, never zero.
- Found and fixed on the way: two OpenAPI schemas with the same name (`CapacityCellOut`) silently replaced each other. A test now fails on duplicate names.
- The home screenshots use Nile Creative, whose data no test changes. The server and browser see the seed's day through a development-only `X-NS-Fixed-Now` header.
- Bar chart category labels now wrap to the width of their bar, so they no longer overlap on mobile. No other screenshot changed.
- The owner, signed in to Delta Studio, now lands on the agency overview; the sign-in test expects it.
- Gate: backend 1,051 tests and 54 import contracts; 341 browser tests on macOS and 341 on Linux (17 skipped on each). Three earlier runs failed and were fixed: a line too long; the new route missing from the security route registry (isolation and role-matrix tests); and the sign-in test still expecting the old "My work" heading. One Linux run had a timeout: the portal users list of a client page was still loading after 5 s. The portal spec then passed twice on its own, and the whole Linux suite passed unchanged.

## S1.10b part 2: operations, project manager and account manager homes (8 Dec 2026)

- Three more homes on the same page (ADR-0044). The project and account homes cover only the projects and clients in the person's scope; the backend tests check that.
- New figures: confirmed work over capacity in the next four weeks; overdue tasks; work waiting for review; deliverables waiting for the client; people booked beyond capacity; budgets nearly or fully used.
- The e2e seed signs in Nile Creative's account manager (colleague03) for the account home's screenshots.
- Gate passed on the first run: backend 1,054 tests and 54 import contracts; 365 browser tests on macOS and 365 on Linux (17 skipped on each).

## S1.10b part 3: sales, HR and My work (8 Dec 2026)

- The last three homes: sales (S-06), HR (S-10) and My work (S-08). S1.10b is complete: all eight role dashboards of FR-ANA-05.
- New figures: value won, win rate and share of target; open pipeline by stage; headcount, on leave today, leave waiting, who is away; one's own tasks by urgency, bookings this week, last week's timesheet and leave left.
- Two new reasons for unavailable figures: no deal closed in the period, and no target set.
- Everyone on the staff now has a home (at least My work), so the empty "no home" state is left for people outside the staff.
- The e2e seed signs in Nile Creative's designer (colleague10) for My work's screenshots.
- KPI tiles no longer cut long values off with "…" (the full value was only in a hover title, which touch and screen-reader users never get). Values wrap at spaces instead; in Arabic, compact amounts such as "١٫١ مليون ج.م." now show whole.
- The Linux browser tests stalled twice (4, then 8 timeouts in unrelated specs; runs of 17 and 31 minutes instead of 7). The Mac was out of memory: the Docker VM's swap was full and the Mac's swap at 6.8 of 8 GB. With one browser worker instead of two, the same suite passed. The gate now runs the browser tests with one worker until memory is freed.
- Gate: backend 1,058 tests and 54 import contracts; 389 browser tests on macOS and 389 on Linux (17 skipped on each), with one browser worker.

## S1.11 part 1: the AI assistant (9 Dec 2026)

- The assistant (FR-AI-01, FR-AI-03; ADR-0045): one provider interface with a local model under Ollama (default `qwen3:8b`, nothing leaves the machine), Claude when the server has an Anthropic key, and a rehearsal stand-in for the browser tests.
- Off until the Owner turns it on after accepting the provider's disclosure (audited); `NS_AI_OFF=1` turns it off everywhere.
- Nine read tools (home figures, profitability, receivables, invoices, tasks, clients, deals, utilization, approvals waiting). Each runs an existing query as the person asking, needs the permission of the page that shows it, and is not offered without it.
- Answers are checked by code: facts must cite a source, every number must be found in its sources (rounding and Arabic digits allowed), calculations are computed from operands, and a reply that is not an answer is not shown.
- Untrusted record text is flagged and logged; secrets, pay, national ids, IBANs and leave reasons are never sent.
- A pooled monthly cap (40 questions per active staff member by default), metering without content, conversations kept 12 months.
- Screens: the AI panel from the header on every page (S-14), Settings: AI (S-74), and the home's greeting and "Ask AI". Only the home screenshots changed.
- The first gate run stopped at the translation check: three headings were passed to a component as keys, which the checker cannot see. They are now translated where they are used.
- A live local model was not run: the Mac lacks the memory for an 8B model next to Docker. Seven decisions to confirm are listed in the [slice report](slices/S1.11.md).
- Gate: backend 1,100 tests and 59 import contracts; 398 browser tests on macOS and 398 on Linux (18 skipped on each), with one browser worker.

## S1.11 part 2a: proposals (9 Dec 2026)

- Write tools that only prepare proposals (ADR-0045 decision 10): change a task, create a task, move booked work, draft one's own expense, plan a sales follow-up. The model's call runs the owning service in a savepoint that is rolled back, so every rule of that service applies; a refusal goes back to the model with its reason.
- A proposal shows what would change, before and after. Only the person who asked confirms it, within 24 hours, and not while AI is off; it then runs as them on the record as it was, and fails with a reason if the record changed. Confirming and dismissing are audited.
- Read tools now return record ids, and three read tools help plan: people, projects, bookings.
- The answer view and a proposal now have screenshots and axe checks in EN/AR × light/dark × desktop/mobile, with the answer stubbed so the screen is the same on every run.
- Fixed from part 1: the audit event for AI settings named the membership instead of the person; the panel's question count used Western digits in Arabic, and its separator looked like an Arabic zero; a link followed from the panel left it covering the page.
- Three decisions to confirm were added to the [slice report](slices/S1.11.md): change orders wait for R2, a proposal can be confirmed at the question cap, follow-ups assume Egypt's time.
- Gate: backend 1,112 tests and 59 import contracts; 406 browser tests on macOS and 406 on Linux (18 skipped on each), with one browser worker.

## S1.11 part 2b: the evaluation suite (9 Dec 2026)

- `make ai-eval PROVIDER=local|claude|rehearsal` asks 396 questions (198 EN, 198 AR) as ten people across Nile Creative and Delta Studio, on a separate copy of the browser tests' seed, each rolled back. The subsets are facts, restricted, proposals, isolation, injection and unknown. Expected values come from the app's own queries as the person asking; grading is by code. The report records the provider, model, prompt and dataset versions, and the two release gates.
- A Claude run needs a key and `--spend`, because it costs money.
- Only the rehearsal stand-in has run (118 of 396). It is not a model: the run checks the harness, and showed the grading catches a proposal on another tenant's request and injected text left unflagged. A local-model run waits for free memory on the Mac; a Claude run waits for a key and approval of the cost.
- The panel lists earlier conversations when it is empty: open one to carry on, or forget it after a confirmation.
- Fixed from part 2a: the tasks tool returned no task ids, so the model could not name a task to change. A test now checks that the read tools give the ids proposals need.
- Two decisions to confirm were added to the [slice report](slices/S1.11.md): the set is generated from the seed rather than hand-labelled, and the suite does not run in CI until CI has a model.
- Gate: backend 1,120 tests and 59 import contracts; 406 browser tests on macOS and 406 on Linux (18 skipped on each), with one browser worker.

## S1.11 part 3: receipt reading (9 Dec 2026)

- On the expense form, with AI on, "Fill in from the receipt" reads an attached photo into the amount, date, currency, category and description (ADR-0045 decision 11). The person checks and saves; the reading saves nothing.
- The organization's provider reads it first (the local vision model, or Claude); Tesseract reads the printed text on the server when no model does. Code checks every value and leaves out any that fails.
- Only one's own clean photo, uploaded for an expense, up to 5 MB. A reading counts towards the cap and is metered; the file read is audited.
- The cap now counts metered usage instead of conversation turns, so forgetting a conversation no longer gives its questions back.
- The backend image installs Tesseract with Arabic and English. Built and checked by hand on a rendered receipt. No vision model has read a receipt yet (no live local model, no Claude key).
- Three decisions to confirm were added to the [slice report](slices/S1.11.md): readings count towards the cap, PDFs are not read in R1, Tesseract also runs for tenants on Claude.
- Gate: backend 1,134 tests and 59 import contracts; 408 browser tests on macOS and 408 on Linux (20 skipped on each), with one browser worker.

## S1.11 part 4: built-in automations (10 Dec 2026)

- Six automations (ADR-0046), each a daily job per organization: deadline risk to the project manager; last week's missing timesheet to its person; budget and retainer thresholds (moved from notifications so they share the switch); overdue invoices at 1, 15, 30, 60 and 90 days to the issuer and the account manager, finance when neither is here; renewals within the notice period to the agreement's owner and the account manager; deals past their close date or untouched for 14 days to their owner.
- They only notify, in the app and by e-mail in English or Arabic, and never change a record. Each message has a key; the same key never notifies or e-mails a person twice. Notifications in general now e-mail only people who had not had that notification yet.
- Settings, Automations: a switch per automation for settings managers, saved at once and audited.
- A new `automations` context reads other contexts through five new public functions; five new import contracts (64 in all). The unused commercial renewal event became `renewals_due`.
- The user confirmed all S1.11 decisions (1 to 20) on 10 Dec 2026.
- Gate: backend 1,151 tests and 64 import contracts; 417 browser tests on macOS and 417 on Linux (21 skipped on each), with one browser worker.

## S1.12 part 1: subscription and entitlements (10 Dec 2026)

- S1.12 is planned in five parts (subscription, export, break-glass, onboarding and template packs, the legacy importer); see the [slice report](slices/S1.12.md).
- One plan in R1, "pilot": AI, the client portal, 25 seats, 50 GB. The operator sets it per organization by hand (`manage.py set_plan`), audited (ADR-0047).
- Enforced at the API through `kernel/entitlements.py`: features outside the plan give `entitlement.not_in_plan`; invitations, reactivations and uploads past the seats or storage give `entitlement.limit_reached`.
- `/me` lists the plan's features and screens hide the rest; Settings, Administration shows the plan and its usage.
- Six decisions were added to the slice report; the user confirmed all six on 10 Dec 2026.
- Gate: backend 1,160 tests and 67 import contracts; 425 browser tests on macOS and 425 on Linux (21 skipped on each), with one browser worker.

## S1.12 part 2: the organization's export (10 Dec 2026)

- The Owner prepares an export in Settings, Administration, confirming the password when the sign-in is older than 5 minutes (ADR-0048). One export at a time.
- A worker writes one zip: a checksummed manifest, a README in English and Arabic, the organization, everyone with a membership, every tenant table as JSON Lines, binary values (invoice and credit-note PDFs) and every file whose scan passed. Secrets (`*_hash`, `*_encrypted`) and identity numbers are left out.
- The archive is kept 7 days, then deleted by a daily job; downloading needs the step-up too, through a signed link valid for at most 5 minutes. Every step is audited.
- A new `lifecycle` context; four new import contracts (71 in all). Not measured yet: the 100-user timing (NFR-PERF-04), which waits for the importer.
- Seven decisions were added to the slice report; the user confirmed all seven on 10 Dec 2026.
- Gate: backend 1,171 tests and 71 import contracts; 427 browser tests on macOS and 427 on Linux (21 skipped on each), with one browser worker. The first run failed on the new browser test only (its second project found the export already waiting); the test was fixed and the whole gate run again.

## S1.12 part 3: break-glass support access (10 Dec 2026)

- A Northstar operator, marked by hand, asks one organization with a reason and at most 72 hours; every Owner is told in the app and by e-mail (ADR-0049).
- An Owner approves in Settings, Administration (step-up), declines, or ends the access at any time.
- The operator holds a support membership: MFA required, no seat, no role, no sensitive class, read at organization scope except compensation, evaluations, the audit log, the export and the AI assistant. Every write is refused at the session; every read that returns data is in the organization's audit log and listed for the Owner; the operator's pages carry a read-only banner.
- Revoking or the end time stops the next request at once; a daily job closes the membership. Every step is audited.
- Six decisions were added to the slice report; the user confirmed all six on 10 Dec 2026.
- Gate: backend 1,186 tests and 71 import contracts; 429 browser tests on macOS and 429 on Linux (21 skipped on each), with one browser worker. Before the gate, axe caught a button whose accessible name did not contain its visible words; it was fixed.

## S1.12 part 4: the onboarding wizard and template packs (10 Dec 2026)

- `/onboarding` (S-02), for Owners and Agency Admins: legal entity, template pack, import clients, invite your team, integrations, then a review with the activation checklist (ADR-0050). Each step can be skipped; the legal entity, the pack and the invitations are found done from records. Finishing needs every step done or skipped.
- Three template packs from the legacy catalogue (social and performance, creative and production, full-service), previewed and applied once. A pack copies skills, positions, job roles, deliverable types with brief fields, services with effort per role and a project template per service, through each context's own use cases, reusing records with the same name. No prices or KPIs are copied.
- Creating an organization opens the wizard; the home page shows a setup card until setup is finished.
- A new `onboarding` context; four new import contracts (75 in all).
- Eight decisions (20 to 27) were added to the slice report; the user confirmed all eight on 10 Dec 2026.
- Gate: backend 1,200 tests and 75 import contracts; 441 browser tests on macOS and 441 on Linux (21 skipped on each), with one browser worker. The only screenshots added are the wizard's 32 new baselines; no existing screenshot changed.

## S1.12 part 5a: the legacy importer, organization and people (10 Dec 2026)

- `manage.py import_legacy` (FR-MIG-01, N-24; ADR-0051) reads the migration toolkit's output only when every file matches the manifest, the validator passed 25/25 and the review queue was signed off, then loads a new organization in one transaction: legal entity, work week, people with roles (those who left included), the organization tree, catalogues, profiles, pay, skills, leave types, decided requests, the leave ledger and holidays.
- Each owning context writes its records through a legacy loader, keeping the interchange's ids. Everything else, and every legacy archive, is kept aside as it was, restricted records encrypted; every legacy id is recorded. The reconciliation is re-run against the database and any difference rolls the import back. The import is audited once.
- No legacy passwords and no verified addresses: people use "Forgot password", confirm their address, and enrol MFA where required (tested end to end).
- On the legacy demo company (on a throwaway database, since dropped): 50 logins, 49 profiles, 30 units; 7,901 records kept aside; all six checks passed in about 4 seconds. The organization's pages read the imported records.
- A new `migration` context with no API; four new import contracts (79 in all).
- Eleven decisions (28 to 38) were added to the slice report; the user confirmed all eleven on 10 Dec 2026.
- Gate: backend 1,210 tests and 79 import contracts; 441 browser tests on macOS and 441 on Linux (21 skipped on each), with one browser worker. No screen changed. The first Linux run stalled when the Mac slept: the saved sessions expired, and four Linux baselines were overwritten with the sign-in page. They were restored, and the Linux run was repeated with sleep prevented.

## S1.12 part 5b: the legacy importer, CRM and commercial (10 Dec 2026)

- The importer now loads lead sources, the pipeline, companies, contacts, leads, opportunities, activities and sales targets through a CRM legacy loader, and services, proposals and agreements through a commercial one (ADR-0051, points 10 to 18).
- CRM records pass the CRM's own field rules: refused optional values are left empty and listed for review; records that cannot exist are kept aside with their dependants; a company entered twice is told apart for merging. Proposals and agreements are numbered in the legal entity's series, priced as Northstar prices, without tax; billing schedules are kept aside until invoices.
- The reconciliation adds every CRM and commercial record loaded or kept aside, agreement value by currency and every proposal's total.
- The toolkit's interchange keeps creation dates and opportunity notes; the demo output still passes 25/25 and the legacy originals are unchanged.
- On the legacy demo company: everything loaded, nine checks passed, about 5 seconds; the CRM, proposals, agreements and sales reports read the imported records (throwaway database, since dropped).
- Ten decisions (39 to 48) were added to the slice report; the user confirmed all ten on 10 Dec 2026.
- Gate: backend 1,213 tests and 79 import contracts; 441 browser tests on macOS and 441 on Linux (21 skipped on each), with one browser worker. No screen changed. The first macOS browser run broke when the Mac slept on battery (sessions expired; no screenshot changed); the browser, semgrep and catalogue stages and the Linux run were repeated on mains power on unchanged code, after every earlier stage had passed.

## S1.12 part 5c: the legacy importer, delivery and time (11 Dec 2026)

- The importer now loads project templates, deliverable types, projects with their members, milestones and risks, tasks and their dependencies, deliverables and campaigns through a delivery legacy loader, and timesheets and time entries through a resourcing one (ADR-0051, points 19 to 27).
- Nothing re-runs a workflow, so the import notifies nobody. Work waiting for a review comes in one step back: tasks in progress, deliverables as drafts keeping their link. Projects are numbered PJ-year-number in start order and billable only on an imported agreement of their own client. Legacy weeks are approved by nobody, with the legacy note, so their time is locked.
- Kept aside next to the loaded record: project money budgets, campaign media spend and legacy results, and every legacy deliverable review. The reconciliation adds every delivery and time record found by its interchange id or kept aside, and the time logged, project budgets and client media spend against the validator's totals.
- The toolkit's interchange keeps creation dates on projects and deliverables; the demo output still passes 25/25 and the legacy originals are unchanged.
- On the legacy demo company: everything loaded, 13 checks passed, 74 review items, about 5 seconds; the projects, tasks, deliverables, campaigns, timesheets, calendar and reports read the imported records (throwaway database, since dropped).
- Part 5 gained a fourth step: invoices, payments and costs move to part 5d.
- Eleven decisions (49 to 59) were added to the slice report; the user confirmed 49 to 53 on 10 Dec 2026 and 54 to 59 on 12 Dec 2026.
- Gate: backend 1,216 tests and 79 import contracts; 441 browser tests on macOS and 441 on Linux (21 skipped on each), with one browser worker, on mains power with the Mac kept awake. No screen changed.

## S1.12 part 5d: the legacy importer, invoices, payments and billing schedules (12 Dec 2026)

- The importer now loads legacy invoices, payments and their allocations through a billing legacy loader, and each agreement's billing schedule through the commercial one (ADR-0051, points 28 to 34). S1.12 is complete.
- Legacy invoices are history: their legacy number, dates and total, one manual line, no tax. Issued ones are frozen as Northstar issues them (rate and parties), issued by nobody, never numbered from a series or sent to the tax authority; cancelled ones are void, drafts stay drafts. Payments come with the method "other" and their agreement in the note; what is not allocated is the client's credit.
- Billing schedule items load open on the agreement's current version, due on its dates; only imported issued invoices that cover an item in full settle it, so an invoice run never bills it twice. One review item per agreement gives what is open and the payments received. Project costs stay aside until vendor bills (R2).
- The reconciliation adds every finance record found or kept aside, payments and invoices by currency and each agreement's billing schedule. `import_legacy --report <file>.md` writes the final reconciliation report, with no personal details.
- On the legacy demo company: everything loaded (10 payments, 20 schedule items), 4 project costs kept aside, 17 checks passed, 86 review items, about 4 seconds; payments, receivables, agreements and reports read the imported records. Report: docs/migration/reports/import-northstar-demo-company.md.
- NFR-PERF-04 measured: the imported demo grown to 100 people with a year of activity (24,010 time entries, 150,003 audit events, 300 files of 1 MB) exported in 19.5 seconds (190,912 rows, a 323 MB archive), against 15 minutes. Throwaway database and storage objects, since removed.
- Decisions 54 to 59 (part 5c) were confirmed on 12 Dec 2026. Eight decisions (60 to 67) were added: the user confirmed all eight on 12 Dec 2026.
- Gate: backend 1,219 tests and 79 import contracts; 441 browser tests on macOS and 441 on Linux (21 skipped on each), with one browser worker, with the Mac kept awake. No screen changed. The first backend run lost 7 file and export tests to the local S3 store, out of volume slots (leftover test buckets and the measurement's empty volumes); they were freed and every stage from the backend tests on was run again on unchanged code.

## S1.13 part 1: R1 security acceptance (12 Dec 2026)

- Every R0 and R1 item of SECURITY_TEST_PLAN §4 was measured against the code. The matrix, with evidence and state, is docs/security/R1_SECURITY_ACCEPTANCE.md (ADR-0052).
- The content security policy is enforced at the edge and by `vite preview`, with no inline scripts or styles and Trusted Types required; any violation fails the browser tests. Two libraries broke it (Radix's scroll lock, Zod's eval probe) and are adapted at build time. An XSS corpus renders as text.
- API rate limits: 1,200 requests a minute per person and 6,000 per organization, open when Valkey is down. Statement timeouts: 5 s in a request, 60 s in a job, answered 503 `busy`.
- Logs are scrubbed of e-mail addresses, long numbers and constraint-error values.
- Audit coverage was measured over the whole suite: 12 of 187 commands that change data wrote no audit event. They are audited now, and the gate fails on any new one; 7 routes are listed with their reasons.
- Also new: cache keys checked to name their organization, the legacy toolkit proven read-only, and AI spend alerts to the Owners at 80% and 100% of the cap.
- Still open for R1: DAST and the image and IaC scans (part 2; the image and IaC scans were proposed in S0.2 and never added), PT-1 to PT-6 (part 3), and AI-01 and AI-04 with a model.
- Decisions 1 to 11 (S1.13.md) were confirmed by the user on 12 Dec 2026.
- Gate: `make ci` passed (backend 1,234 tests, 79 import contracts, the audit coverage check: 174 commands audited, 9 routes listed; dependency audits; 445 browser tests on macOS, 21 skipped, under the enforced policy with no violation). No screen changed. The Linux browser run failed twice before any test ran: its servers did not start within 3 minutes, because the Mac was on battery in Low Power Mode with swap nearly full. The user chose to push without it. **It is owed, and runs first at the next gate.**
- The gate's dependency audit found 7 new Django advisories (fixed in 5.2.20); Django went from 5.2.19 to 5.2.20, a patch release of the same LTS line.

## S1.13 part 2: security scans (12 Dec 2026)

- S0.2's checks, run once by hand on 8 Dec 2026, are now in the gate: `make iac-scan` (in `make ci`, about 6 seconds) runs `tofu fmt -check`, Trivy's configuration scan of `infra/`, actionlint, hadolint and the pinned-actions check. Trivy's 5 accepted findings are listed with reasons in `infra/.trivyignore.yaml`. The tasks' outbound rule was narrowed to HTTPS and SMTP out of the cell (ADR-0053).
- `make image-scan` (a release check) builds the three images and fails on a fixable high or critical vulnerability, writing an SBOM per image. The first scan failed on all three; the images now take the distribution's security updates at build, and the backend image has no pip. Now 0 findings.
- `make dast` (a release check) runs OWASP ZAP's passive baseline, signed in, against the staff app, the portal and the API's contract on the browser tests' stack. No high or medium alert. Two missing headers were added (`Permissions-Policy`, `Cross-Origin-Opener-Policy`) at the edge, in the preview and in nginx; the other low alerts are accepted with reasons (S1.13 decision 18).
- The nginx image now sends the full content security policy, kept equal to the edge's by `check:csp`.
- `tofu validate` by hand: network, staging, production and bootstrap valid.
- Gate: `make ci` passed (backend 1,234 tests, 79 import contracts, audit coverage, dependency audits, `iac-scan`, 445 browser tests on macOS with 21 skipped). No screen changed.
- The Linux browser run owed from part 1 ran first, with Low Power Mode off: 445 passed, 21 skipped, no screen changed (13.5 minutes).
- Decisions 12 to 18 (S1.13.md) were confirmed by the user on 13 Dec 2026.

## S1.13 part 3a: performance dataset, harness, PT-1 and PT-5 (13 Dec 2026)

- Decisions 12 to 18 (part 2) were confirmed by the user on 13 Dec 2026.
- `make perf-seed` builds Atlas Agency in `northstar_perf` in about a minute: 150 staff, three years of projects, time, invoices and payments (136,948 time entries, 1,199 invoices). The structure goes through the application; the history is bulk-inserted, marked billed as invoice runs mark it.
- The harness: k6 2.4.0 in its container (`make perf`), the API as a cell runs it (`make perf-api`), sign-in through the real API within allauth's limit with saved sessions, and `make perf-job` for background jobs (ADR-0054).
- PT-1, 200 users for 30 minutes: reads p95 59 ms, writes 83 ms, dashboards 141 ms, no failed request of 72,919. PT-5: dashboards p95 173 ms; the nightly reconciliation 4.0 s. All targets met on this machine (docs/quality/PERFORMANCE_BASELINE.md).
- The first runs failed on the scripts, not the app: wrong date formats, and people sent to pages their role may not open (403, rightly). Each virtual user now opens only what their permissions show.
- Watch item: the invoice list is not paginated (227 ms at 1,199 invoices).
- Gate: `make gate` passed (backend 1,234 tests, 79 import contracts, audit coverage, dependency audits, `iac-scan`, 445 browser tests on macOS and on Linux, 21 skipped). No screen changed.
- Decisions 19 to 24 (S1.13.md) were confirmed by the user on 13 Dec 2026.

## S1.13 part 3b: PT-2, PT-3 and PT-6 (13 Dec 2026)

- `make perf-seed` now also builds the scenarios' small agencies beside Atlas, in about 7.5 minutes: 20 billing studios with 200 agreements each, all due this month and e-invoicing on, and 300 team studios of 20 people with last week filled in.
- `make perf-sessions` signs PT-3's 5,700 staff in within the process (the real session and organization code, no password check; staff without two-factor only), in about 3 minutes. Through the API, at allauth's limit, it would take more than three hours.
- PT-2, the 20 studios at once: each month's run took 2.6 s at most (target 60 s); 4,000 drafts, all issued, no failed request; no gap in any invoice series, and every issued invoice has its e-invoice submission. The queue drain is not measurable without a provider.
- PT-3, 90% of 5,700 staff submitting last week at four times the plan's rate: reads p95 109 ms, writes 102 ms, no contention, none of 10,260 requests failed.
- PT-6, Atlas's export (150 people): 11.9 s against 15 minutes.
- Results in docs/quality/PERFORMANCE_BASELINE.md. From PT-3 on the Mac was on battery (above 90%, Low Power Mode off).
- Gate: `make gate` passed on battery with Low Power Mode off, as the user chose (backend 1,234 tests, 79 import contracts, audit coverage, dependency audits, semgrep, `iac-scan`, 445 browser tests on macOS and on Linux, 21 skipped). No screen changed. The first run stopped at semgrep's self-test (PyPI timed out fetching semgrep), so the stages from there on were run on the same code; in that run, the first 35 Linux browser tests could not reach the Linux browser container (socket hang up) while the other 410 passed, and the Linux run was repeated and passed in full.
- Decisions 25 to 31 (S1.13.md) were confirmed by the user on 13 Dec 2026.

## S1.13 part 3c: PT-4 fairness, the rate-limit review and the G-REL-4 check (14 Dec 2026)

- PT-4 runs 1,000 organizations: the 999 small ones work throughout while Atlas floods the assistant and the export, then sends costly requests above its limit. Its first runs found three ways one organization could slow the others, each within every limit: questions to the assistant holding the API's threads, costly requests taking the database (the others' p95 37 s), and exports one after the other.
- ADR-0055 limits them: the assistant three at a time per organization; 4 requests served at once per organization and 8 waiting up to 2 s, in turn; one export an hour. The rate limits a minute were reviewed and kept.
- The user chose on 14 Dec 2026 that a request over the limit waits a moment. With 4 waiting places and no turn, 0.73% of Atlas's normal PT-1 traffic was refused; served in turn with 8 waiting places, 0.015%, and Atlas's reads were quicker than with no limit the same day. A waiting request holds an API thread, so PT-4 now runs on 24 threads, a cell's two smallest tasks.
- PT-4: the others' p95 74 ms during the flood against 90 ms before; every cap engaged; none of the others' requests failed; 1.1 s while Atlas sent costly requests.
- `tools/perf/check.py` checks G-REL-4 after every `make perf`. PT-1 on 14 Dec was slower in the tail than on 13 Dec with or without the limits (memory swapped out; medians unchanged), so the 13 Dec run stays its baseline.
- A Mac worker could not build exports or send e-mail (its pool's processes start fresh); every task is now imported while Django starts.
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,242 tests, 79 import contracts, audit coverage, dependency audits, semgrep, `iac-scan`, 445 browser tests on macOS and on Linux, 21 skipped). No screen changed.
- Decisions 32 to 39 (S1.13.md) were confirmed by the user on 14 Dec 2026.

## S1.13 part 4: the restore drill, the game day and the runbooks (14 Dec 2026)

- `make restore-drill` (ADR-0056) backs up `northstar_perf` and its files, restores beside it, and reconciles every table's rows, the schema, row-level security, policies and grants; then checks isolation as the app role and the files' checksums. Passed: 1.14 million rows, 130 tables, 119 policies, 83 files; recovery 12.8 s against RTO 4 h. RPO ≤ 15 min waits for the cloud drill.
- `make game-day` stopped each local service in turn. With Valkey down every request failed with 500, sign-in included; with the queue down, an export or an upload would have failed after saving. ADR-0057: the cache now misses when Valkey is down (its limits open), a job a change asks for waits in the outbox when the queue is down, and e-mail is sent at once. Run again: every probe answered with any one service down, except a download with file storage down, as planned.
- The local queue (ElasticMQ) loses its queues when it restarts, and kombu's SQS transport then fails in the worker: not patched; RUNBOOKS restarts the worker.
- `make backup` and `make files-restore`; [RUNBOOKS](../operations/RUNBOOKS.md) for this Mac.
- The first gate found that the drill's own test committed the damage it makes (psycopg commits when a connection's `with` block ends), which broke later tests on the same test database; it now rolls back, and a test checks the database is left as it was.
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,251 tests, 79 import contracts, audit coverage, dependency audits, semgrep, `iac-scan`, 445 browser tests on macOS and on Linux, 21 skipped). No screen changed.
- Decisions 40 to 49 (S1.13.md) were confirmed by the user on 14 Dec 2026.

## S1.13 part 5a: the pilot rehearsal (14 Dec 2026)

- `make pilot-rehearsal` runs MIGRATION_STRATEGY §7 on this Mac, from a legacy company's database to one person of each role signed in: the copy, the toolkit's profile, transform and validation, a fresh database, the import with its reconciliation, and every role's first sign-in through the real flows (forgot password, address confirmation, two-factor enrolment). E-mail stays in memory and the breached-password check is answered offline.
- The legacy demo company (50 people): passed in 25.5 s; 25 of 25 checks, 17 of 17 reconciliation items, 11 roles signed in and opened their pages with the imported records. Record: docs/migration/reports/pilot-rehearsal-2026-12-14.md.
- Found: a read-only SQLite connection updates the original's `-shm` file (its time; the data and the database's hash were unchanged). The rehearsal and the toolkit now copy the files byte for byte and open only the copy. The plan's seats must be set before a final run.
- Part 5 is now three steps: 5a the rehearsal, 5b the accessibility and localization review with the screenshot threshold, 5c the release notes and the acceptance pack.
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,254 tests, 79 import contracts, audit coverage, dependency audits, semgrep, `iac-scan`, 445 browser tests on macOS and on Linux, 21 skipped). No screen changed.
- Decisions 50 to 54 (S1.13.md) were confirmed by the user on 14 Dec 2026.

## S1.13 part 5b: the accessibility and localization review (14 Dec 2026)

- `sweep.spec.ts` opens 60 of the 62 routes of both apps as someone who may open each, on the desktop in English and light and in Arabic and dark, and on the phone in Arabic and light: a heading, loaded, language and direction, axe (WCAG 2.2 AA) and no sideways scrolling. A route missing from the sweep fails it. Found: the portal's invitation page had no heading when its link was missing or used; fixed.
- `keyboard.spec.ts`: J1, the skip link, J5's week and J7's approval in English and Arabic, and leave asked for and approved in Arabic, with Tab and Shift+Tab only and the focus always visible. Found: a dialog removed by its page as it closed lost the focus; the design system's dialogs and drawers now give it back to their opener.
- Arabic: the catalogues' tests check the same values in both languages, all six plural forms, Arabic letters and punctuation; the API's error titles and the 124 e-mail templates are checked in both languages. First-pass review: "holidays" completed, and «مشروعات», «الاتفاق» and «سجل الساعات» used throughout. `tools/i18n/review_sheet.py` writes the sheet for the native reviewer (2,256 texts).
- Screenshots compare at 0.2% of a screen (was 1%): 205 out-of-date screenshots taken again (105 macOS, 100 Linux), each compared with its old copy: later slices' navigation and header, no page content changed.
- Record: docs/quality/ACCESSIBILITY_AND_LOCALIZATION_REVIEW.md. The screen-reader pass, the native Arabic review and the screenshots' approval are a person's.
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,380 tests, 79 import contracts, audit coverage, dependency audits, semgrep, `iac-scan`, 846 browser tests on macOS and on Linux, 210 skipped).
- Decisions 55 to 61 (S1.13.md) were confirmed by the user on 14 Dec 2026.

## S1.13 part 5c: the release notes and the acceptance pack (14 Dec 2026)

- docs/release/R1_RELEASE_NOTES.en.md and .ar.md, for the pilot agencies' owners and administrators: what R1 does, what it does not yet, known limitations, and the release conditions.
- docs/release/R1_ACCEPTANCE.md: every R1 criterion of ACCEPTANCE_CRITERIA §2 and §3 and every G-REL gate with its state and evidence; "met" only when a gate test proves it. What is open before the pilots, and the product owner's sign-off (DoD-11).
- Found by the pack: six R1 rules were not enforced by name (DoD-4). SOD-6, E-8 and N-15 now have named tests (two new: a confirmation checked against the policy as it is then; an evaluation action asked for by a model is refused and logged); N-20, SOD-7 and N-24 are listed. All 65 rules of R0 and R1 are enforced.
- Also found: the journeys that change data run in English only (G-REL-1 partial), J8 has no browser journey, and security acceptance is partial (AI-01, AI-04 need a model run; AI-07 a legal review). The notes and the pack say so; part 5d runs the journeys in Arabic and adds J8.
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,399 tests, 79 import contracts, rule coverage 65 of 65, audit coverage, dependency audits, semgrep, `iac-scan`, 846 browser tests on macOS and on Linux, 210 skipped). No screen changed.
- Decisions 62 to 67 (S1.13.md) were confirmed by the user on 14 Dec 2026.

## S1.13 part 5d-1: J2 to J5 in Arabic (14 Dec 2026)

- The journeys of J2 (a lead to an agreement), J3 (a project from the template, the timeline), J4 (booking and splitting) and J5 (logging, the timer, the week submitted and approved) run from start to finish in English and in Arabic. The Arabic runs change «دلتا ستوديو», Delta Studio's twin with its own people, seeded the same way.
- `e2e/support/text.ts`: the journeys read their texts from the apps' catalogues and write numbers as the apps do (Arabic-Indic digits).
- Found and fixed: a project created from a template in Arabic got the template's English titles (now the creator's language); the staff app never kept a person's language, so staff e-mails were always English (now kept when a signed-in person switches, as in the portal).
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,400 tests, 79 import contracts, rule coverage 65 of 65, audit coverage, dependency audits, semgrep, `iac-scan`, 858 browser tests on macOS and on Linux, 216 skipped). No screen changed.
- Decisions 68 to 72 (S1.13.md) were confirmed by the user on 19 Dec 2026.

## S1.13 part 5d-2: J7, J8, J9, J11, J14 and J15 in Arabic (14 Dec 2026)

- The journeys of J7 (the portal: changes asked for and answered), J9 (the invoice run, a payment, a credit note), J11 (the Owner's review), J14 (the AI assistant) and J15 (support access, the export) run from start to finish in English and in Arabic. A new J8 journey (`change-orders.spec.ts`) takes a change order on a retainer from the Owner's draft to the finance manager's approval, the client's acceptance in the portal and the agreement's second version, in both languages. With part 5d-1, every R1 journey runs in both languages: G-REL-1 is met locally.
- The Arabic runs of J7, J8, J14 and J15 change «لوتس للإبداع», Lotus Agency's twin, written in Arabic, with its own owner, a finance manager and Oasis Water's portal user.
- Found and fixed: a number given to a plain message value was written in Western digits on Arabic screens (now in the language's digits, in every app); the portal showed proposals and change orders in the document's language, so change orders on an agreement made without a proposal were English for every client (now the reader's language); the portal's line quantities were in Western digits; `make quick` stopped at start-up when it ran tests in parallel.
- Gate: `make gate` passed on mains power with Low Power Mode off (backend 1,401 tests, 79 import contracts, rule coverage 65 of 65, audit coverage, dependency audits, semgrep, `iac-scan`, 880 browser tests on macOS and on Linux, 221 skipped). The Arabic portal proposal's eight screenshots changed (Arabic lines, the agency's Arabic name, Arabic digits) and were checked by eye.
- Decisions 73 to 76 (S1.13.md) were confirmed by the user on 19 Dec 2026.

## S1.14: sign-in with e-mail and password only (19 Dec 2026)

- The product owner asked to "remove Two-factor code from all project, just mail and password to sign in" and chose to remove it from the product (ADR-0058). allauth's `mfa` app is gone and its endpoints answer 404. `/me` no longer has the two-factor fields, and the problem `auth.mfa_required` is gone. The staff app and the portal go from the password straight in. The code and set-up pages, their texts in both languages, and `make demo-code` are removed.
- Kept: sign-in limits, the breached-password check, reset without enumeration, e-mail confirmation, step-up with the password, and the 30-minute idle session for privileged roles, `COMP` and `HLTH` holders and support (`Actor.privileged`). THREAT_MODEL TM-09's residual risk is now high, accepted by the product owner.
- Gate: `make gate` passed (backend 1,398 tests, 79 import contracts, rule coverage 65 of 65, audit coverage, dependency audits, semgrep, `iac-scan`, 874 browser tests on macOS and on Linux, 218 skipped). No screen changed.
- Decisions 68 to 76 (S1.13.md) and 77 to 82 (S1.14.md) were confirmed by the user on 19 Dec 2026.

## S1.15: a demo agency three months into Northstar (19 Dec 2026)

- The product owner asked for three months of demo data for every role, "acts like live agency gets this product 3 months ago". `make demo` now runs `demo_agency`. It builds Horus Creative, 26 people in every staff role plus three portal clients, and replays thirteen weeks of work, sales, approvals, billing, leave and expenses through the use cases with the clock frozen at each moment (LOCAL_DEVELOPMENT, Demo data).
- Found while building it, both as designed: a contractor cannot hold project tasks in R1 (staff only), and an account manager cannot see a sales rep's proposal (the rep turns it into the agreement).
- Gate: not yet run. The battery was at 38%, so the gate waits for mains power. The branch is pushed; main is not.
- Decisions 83 to 86 (S1.15.md) wait for the user's confirmation.

## How to resume

1. Run `git -C ~/northstar-platform status` and `git log -3`, and compare with the table above.
2. Read the "working notes" of the slice in progress.
3. Tooling: uv lives in the session scratchpad; if it is gone, install uv again. Use `make ci UV=uv PNPM="corepack pnpm"` with `NS_PGBOUNCER_PORT=6432` and `COREPACK_ENABLE_DOWNLOAD_PROMPT=0`. Stage everything before `make ci` (the API client check diffs against the index).
