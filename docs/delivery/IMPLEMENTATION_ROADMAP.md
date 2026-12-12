# Implementation roadmap — Gate 7 (proposal)

Phase Eleven of the brief, governed by **Gate 7** (approve the implementation roadmap) and **Gate 8** (begin incremental reconstruction).

**No product code is written until both are approved** ([GATE_8_READINESS.md](GATE_8_READINESS.md)).

**Inputs:**

- Roadmap shape (R0–R3): [../product/PRODUCT_ROADMAP.md](../product/PRODUCT_ROADMAP.md)
- Architecture: [../architecture/](../architecture/)
- UX specs: [../ux/](../ux/)
- AI strategy: [../ai/](../ai/)
- Security: [../security/](../security/)
- Migration: [../migration/](../migration/)
- Quality gates: [../quality/](../quality/)

## Local only, for now (8 Dec 2026, ADR-0043)

The user decided that Northstar stays on the developer's Mac, with no cloud hosting costs.
- No AWS accounts are created and no domains are bought.
- Every service runs in Docker; `make dev` runs the whole product. The commands are in [../operations/LOCAL_DEVELOPMENT.md](../operations/LOCAL_DEVELOPMENT.md).
- **The scope is unchanged.** Features that normally call a paid service use an adapter with a free local implementation:
  - AI through a local open-weights model, with Claude when a key is set;
  - e-mail through Mailpit;
  - e-invoicing by hand, or through a simulated provider.
- ADR-0043 lists every external service, its local alternative, and the few that genuinely need one.
- The production infrastructure code (S0.2) is kept, but not activated.
- Every feature is built and tested locally. Only the R1 exit (pilot agencies using Northstar from their own offices) needs hosting, and real e-invoice submission needs X2. Both are your decision when the product is ready.

The tables below show these changes where they apply.

Every slice is a **vertical slice**: database, backend, API, frontend (EN/AR), permissions, tests per rule ID, docs. It is done only when the Definition of Done is met ([../quality/ACCEPTANCE_CRITERIA.md §1](../quality/ACCEPTANCE_CRITERIA.md)). Frontend and backend are never built in separate waves (brief §14).

## 1. Planning assumptions (confirm at Gate 7)

| Item | Assumption |
| --- | --- |
| Team | 7 engineers: 1 platform/SRE, 3 backend, 2 full-stack, 1 frontend (design system); plus 1 product designer, 1 bilingual QA engineer and 1 product owner (you or a delegate). **A smaller team stretches the calendar roughly proportionally** |
| Organization | **Platform squad** (kernel, identity, CI/CD, infrastructure, import) · **Squad A** People & Delivery (people, leave, delivery, resourcing, portal) · **Squad B** Commercial & Finance (CRM, commercial, billing, e-invoicing). The frontend engineer builds the design system, then joins the squads |
| Cadence | 2-week iterations; demo at the end of each iteration on staging in both languages; release review at the end of each R-milestone |
| Start | Week 1 = the first Monday after Gate 8 approval. The illustrative dates below assume **4 Jan 2027** |
| Estimates | **Engineer-weeks with ±30% uncertainty.** Re-estimated after R0 using measured velocity |

## 2. Pinned technology versions (checked against PyPI and npm on 30 Nov 2026)

| Component | Pin | Reason |
| --- | --- | --- |
| Python | 3.13.x | Used in all spikes; supported by Django 5.2 and every library below |
| Django | **5.2 LTS (5.2.20)** | LTS line per ADR-0003 (6.1.3 is current but not LTS). Planned upgrade to the next LTS (6.2) after its release, before 5.2 reaches end of life (April 2028) |
| django-ninja | 1.8.0 | Spike-verified |
| django-allauth | 65.23.0 | ADR-0013 |
| psycopg | 3.3.9 | Spike-verified |
| Celery | 5.7.0 | ADR-0007 |
| WeasyPrint | 70.0 | Spike-verified (Arabic PDF) |
| Anthropic Python SDK | 2.14.0 | ADR-0015; default model `claude-opus-5-5` (configuration) |
| PostgreSQL | 17 (managed) | Spike-verified (17.12). Adopt 18 when the managed service offers it in the target region, after a compatibility test |
| Node.js (tooling) | 24 LTS | Build tooling only |
| React | 19.3.1 | ADR-0004 |
| **TypeScript** | **6.0.3** (not 7.0.2) | typescript-eslint 8.74.0 supports TypeScript < 6.1; revisit TypeScript 7 when linting supports it |
| Vite | 8.4.0 | — |
| TanStack Query / Router / Table | 5.108.4 / 1.170.46 / 9.3.1 | — |
| React Hook Form / Zod | 7.92.0 / 4.6.7 | — |
| FormatJS (`@formatjs/intl`) | 6.2.1 | ICU, Arabic plurals |
| Tailwind CSS | 4.3.5 | With the logical-properties lint rule |
| Radix primitives | latest 1.x | — |
| ECharts | 6.1.0 | Chart RTL spike in S0.6 |
| Playwright / Vitest | 1.65.1 / 5.1.2 | — |
| Semgrep | 1.187.0 | Custom rules verified in Phase Eight |

Versions are locked with lockfiles. Upgrades go through Renovate with the full CI gate.

## 3. R0 — Foundation (weeks 1–10)

| Slice | Scope | Squad | Estimate (eng-wk) | Done when (rule and acceptance IDs) |
| --- | --- | --- | --- | --- |
| **S0.1 Repository and CI** | New monorepo (backend / frontend / infra / docs); tooling; CI with G-PR-1..4, 11, 13; Semgrep custom rules moved in; Renovate; branch protection | Platform | 3 | CI blocks on lint, types, tests and security; `check_catalogue.py` runs in CI |
| **S0.2 Infrastructure** | **Local (in use):** every service in Docker, `make dev`, demo data, local backups and restore. **Production (code kept, not activated, ADR-0043):** OpenTofu modules for the cells (VPC, ECS, RDS, S3, SQS, Valkey, KMS, CloudFront, WAF), production images, deploy pipeline. Accounts and domains wait for a hosting decision | Platform | 6 | `make dev` runs the whole product; a `make db-restore` drill passes; IaC validates. Staging deploys and the cloud restore drill come with hosting |
| **S0.3 Tenancy kernel** | Tenant transaction middleware and worker base task; RLS and composite-FK migration helpers; isolation test generator; outbox; idempotency; audit writer; injected clock | Platform + 1 backend | 5 | R-1..R-5 green; G-PR-5 and G-PR-7 active |
| **S0.4 Identity and policy** | allauth (password, MFA, passkeys, invites, reset, sessions, step-up); identities, memberships, role templates, scopes, classes; policy module (`can`, `scope_filter`, `visible_fields`, `sod_check`); matrix test generator | 2 backend | 7 | SOD-2, SOD-3, SOD-9 and N-23 green; ST-AUTHN-01..06 and ST-AUTHZ-01/03 green |
| **S0.5 Frontend foundation** | `packages/ui` tokens (from DESIGN_SYSTEM, CI-checked contrast and palette); app shell (EN/AR, RTL); auth flows; generated API client; DataGrid, forms, the five states; Playwright and visual-regression harness | Frontend + 1 full-stack | 8 | DESIGN_SYSTEM checks in CI; shell passes axe in EN/AR × light/dark × desktop/mobile |
| **S0.6 Spikes deferred from Gate 6** | Chart RTL (ECharts vs visx); scheduler/Gantt library vs build; PgBouncer or RDS Proxy integration test of RLS (the open item from SPIKE_RESULTS) | 1 full-stack + platform | 2 | Decisions recorded as ADRs |
| **S0.7 Files and notifications** | Upload intents, malware scan, quarantine, signed URLs; email (SES) with bilingual templates; in-app notifications | 1 backend | 3 | ST-FILE-01..04 green |
| **S0.8 Proof slice: companies and contacts** | Full vertical slice: list, record, create, edit, search, CSV import and export, audit, isolation, EN/AR | Squad B + frontend | 3 | L-1 (contacts part), N-22 and the isolation suite green; demoed on staging |
| **Total R0** | | | **≈ 37 eng-wk** (10 calendar weeks at 7 engineers, with platform work on the critical path) | **R0 exit:** isolation suite green; restore drill passed; MFA enforced; proof slice deployed in both languages |

## 4. R1 — Pilot MVP for Egyptian agencies (weeks 11–36)

| Slice | Scope (FR IDs) | Squad | Eng-wk | Weeks | Key rules and acceptance |
| --- | --- | --- | --- | --- | --- |
| S1.1 Organization and people | Departments, teams, positions, profiles, sensitive classes, effective-dated policies, holidays (FR-PPL-01, FR-TEN-02, FR-TEN-04) | A | 6 | 11–13 | N-21; ST-AUTHZ-05 |
| S1.2 Leave and approvals engine | Leave types, policies, ledger, requests, generic approvals engine and inbox, capacity profiles (FR-PPL-02, FR-RES-01) | A | 6 | 14–16 | A-7, A-8, N-12..N-14, SOD-1 |
| S1.3 CRM | Leads, opportunities, pipeline board, activities, custom fields (FR-CRM-01..05) | B | 6 | 11–13 | L-1..L-5 |
| S1.4 Commercial | Service catalogue, rate cards, cost rates, proposal builder and PDF, agreements (types, retainers, billing schedules), change orders (FR-COM-01..03, 05, 06) | B | 10 | 14–18 | L-6..L-10, N-1, N-2; R-6 |
| S1.5 Delivery | Projects from templates, tasks (list, board, timeline), dependencies, deliverables, internal review, risks (FR-DEL-01..05) | A | 8 | 17–20 | L-11, L-12, D-1..D-7, D-9, D-10 |
| S1.6 Resourcing and time | Scheduler (confirmed and tentative), bookings, time entry, timesheets with approval and lock (FR-RES-02, FR-TIM-01, FR-TIM-02) | A | 8 | 21–24 | D-8, N-3, N-11 |
| S1.7 Billing | Tax codes, FX, invoice runs, invoices, credit notes, payments and allocations, expenses (FR-FIN-01..03, 06..08) | B | 10 | 19–23 | L-13..L-15, SOD-5, N-5..N-7, N-9, N-10 |
| S1.8 Egypt e-invoicing | Provider adapter, submission, status, rejection handling (FR-FIN-04). Locally: registration by hand and a simulated provider | B | 5 | 24–26 | N-8; sandbox acceptance ≥ 98% once a provider is contracted (X2) |
| S1.9 Client portal v1 | Branding, invites, approvals (deliverables, proposals, change orders), invoices (FR-POR-01..03, FR-DEL-04) | A | 6 | 29–31 | SOD-8, N-4, N-19 |
| S1.10 Analytics and dashboards | Read models, reconciliation job, role dashboards, profitability, utilization (FR-ANA-01..05). S1.10 delivered Insights; S1.10b the eight role dashboards | A + B | 8 | 25–29 | L-15, L-16, N-17; PT-5 |
| S1.11 AI v1 and automations | Assistant (scoped tools, proposals, metering, caps, opt-in), agents that carry out actions with preview and confirmation, receipt reading; built-in automations (FR-AI-01..03, FR-AUT-01). Two providers behind the adapter: a local open-weights model (Ollama, free) and Claude (when a key is set) | Platform + 1 backend | 8 | 24–31 | SOD-6, E-8, N-15; AI eval gates, reported for both providers |
| S1.12 Tenant lifecycle and onboarding | Subscription and entitlements, tenant export, break-glass, onboarding wizard, template packs, **legacy importer** (FR-TEN-03..05, FR-IAM-06, FR-MIG-01) | Platform | 8 | 20–30 | SOD-7, N-20, N-24; post-load reconciliation |
| S1.13 Pilot hardening | PT-1..PT-6, DAST, accessibility and localization review, runbooks, pilot data dry runs | All | 9 | 33–36 | R1 security acceptance (SECURITY_TEST_PLAN §4); G-REL-1..7 |
| **Total R1** | | | **≈ 98 eng-wk** | 26 weeks | **R1 exit (pilot go):** 3–5 pilot agencies live; ETA-accepted invoices; one month-end closed in-product per pilot |

## 5. R2 and R3 (epic level; re-planned at the R1 review)

| Release | Weeks (indicative) | Epics |
| --- | --- | --- |
| R2: results loop, integrations, KSA, GA Egypt | 37–60 | Connector partner and Client 360 results; client reports with AI narrative; Xero and QuickBooks sync; Google and Microsoft calendar and email; public API, webhooks and MCP; proofing; e-signature; **ksa-1 cell + ZATCA**; AI time pre-fill; document intake; vendor bills; payroll export; **third-party pentest; GA** |
| R3: foresight, people, enterprise | 61–84 | Capacity-aware proposals; scope-creep detection; estimate calibration; client health; allocation recommendations; **evaluations (E-1..E-8)** and development plans; automation builder; SSO and SCIM; payment links; UAE readiness |

## 6. Timeline (illustrative dates assume Gate 8 approval and a 4 Jan 2027 start)

```mermaid
gantt
  title Northstar reconstruction - R0 and R1 (illustrative)
  dateFormat YYYY-MM-DD
  axisFormat %d %b
  section Platform
  S0.1 Repo and CI            :p1, 2027-01-04, 2w
  S0.2 Infrastructure         :p2, 2027-01-04, 6w
  S0.3 Tenancy kernel         :p3, 2027-01-18, 5w
  S0.4 Identity and policy    :p4, 2027-01-25, 6w
  S0.7 Files and notifications:p5, 2027-02-22, 3w
  S1.12 Tenant lifecycle and importer :p6, 2027-05-17, 10w
  S1.11 AI v1 and automations :p7, 2027-06-14, 7w
  section Frontend
  S0.5 Frontend foundation    :f1, 2027-01-04, 8w
  S0.6 Deferred spikes        :f2, 2027-02-15, 2w
  section Squad A People and Delivery
  S1.1 Org and people         :a1, 2027-03-15, 3w
  S1.2 Leave and approvals    :a2, after a1, 3w
  S1.5 Delivery               :a3, after a2, 4w
  S1.6 Resourcing and time    :a4, after a3, 4w
  S1.10 Analytics             :a5, after a4, 4w
  S1.9 Client portal          :a6, after a5, 3w
  section Squad B Commercial and Finance
  S0.8 Proof slice            :b0, 2027-02-22, 3w
  S1.3 CRM                    :b1, 2027-03-15, 3w
  S1.4 Commercial             :b2, after b1, 5w
  S1.7 Billing                :b3, after b2, 5w
  S1.8 Egypt e-invoicing      :b4, after b3, 3w
  section Readiness
  S1.13 Pilot hardening       :h1, 2027-08-16, 4w
  Pilot go decision           :milestone, m1, 2027-09-13, 0d
```

## 7. Critical path and external dependencies

| # | Dependency | Needed by | Owner | Impact if late |
| --- | --- | --- | --- | --- |
| X1 | **Egyptian legal opinion** (hosting and AI transfers) | Before any hosting (decides whether pilot data lives in `mena-1` or `eg-1`; an `eg-1` cell adds about 4 weeks of platform work). Not needed while local | Founder / counsel | Pilot slips |
| X2 | E-invoicing provider (Egypt) contract and sandbox | Before submitting real e-invoices; everything else works locally | Product / finance | Real ETA submission waits, and so does pilot go |
| X3 | Team hired and onboarded | Week 1 | Founder | Calendar stretches proportionally |
| X4 | AWS organization, billing and domains | **Not needed while local (ADR-0043).** Needed only when hosting is approved | Founder / platform | Nothing while local |
| X5 | Pilot agencies (3–5) recruited, data copies obtained, freeze dates agreed | Week 26 | Founder / product | No pilot |
| X6 | UX studies U1–U6 (prototype tests) | Weeks 1–10, alongside R0 | Designer / product | Rework in R1 screens |
| X7 | Odoo-scope decision (open since Gate 5) | Week 20 (before the importer is finished) | You | A second importer may be needed |
| X8 | Connector partner (R2) and accounting decisions | Week 30 | Product | R2 slips |

## 8. Governance during build

- **Gate reviews:**
  - End of R0: architecture conformance; isolation, security and restore evidence.
  - End of R1: pilot readiness, using G-REL-1..7 and the ACCEPTANCE_CRITERIA module checks.
- **Change control:** scope changes go through the product owner. Architectural deviations need a new ADR. Rule changes are edits to the catalogue, reviewed like code.
- **Reporting:** every 2 weeks:
  - burn-up by slice;
  - rule-ID coverage;
  - quality dashboard (QUALITY_GATES §6);
  - risks;
  - external dependencies.
- **Legacy app:** frozen (ADR-0022). The three legacy security fixes (TD-04, TD-05, TD-07) are done only if real users depend on it before pilot cutover (about 1 eng-week, optional).

## 9. Execution risks

| Risk | Likelihood / impact | Mitigation |
| --- | --- | --- |
| Under-staffed team | High / High | Re-plan from R0 velocity. Cut R1 scope in this order: portal analytics extras → AI v1 → expenses (keep the billing core, leave, delivery, time and portal approvals) |
| Arabic/RTL quality underestimated | Medium / High | Design-system-first (S0.5); bilingual QA from week 1; visual baselines in CI |
| E-invoicing integration complexity | Medium / High | Provider chosen by week 18; adapter behind an interface; sandbox tests early |
| Isolation defect | Low / Critical | Kernel first (S0.3); generated suite as a non-waivable gate |
| Scope creep from AI features | Medium / Medium | AI v1 limited to the assistant and built-ins in R1; evaluation gates |
| Legal opinion forces `eg-1` hosting | Medium / Medium | Infrastructure portable by design (ADR-0010); +4 weeks of platform buffer reserved in weeks 26–30 |
