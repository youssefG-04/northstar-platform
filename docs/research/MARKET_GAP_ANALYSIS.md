# Market gap analysis

Classification follows the brief:

- **A** — essential market-standard features.
- **B** — features competitors execute better than average.
- **C** — features that could differentiate us.
- **D** — innovative opportunities.

"Gap" means *not found in the 21 products studied, or found only partially*. It is **not** a claim about the whole market. Evidence levels (V/S/K) are as defined in [GLOBAL_COMPETITIVE_RESEARCH.md](GLOBAL_COMPETITIVE_RESEARCH.md).

## A. Essential market-standard features (must ship for credibility)

| # | Capability | Market evidence | Legacy status (Gate 1) |
| --- | --- | --- | --- |
| A1 | Projects and tasks with list, board, timeline and calendar views; dependencies; templates | All PSA and work-management tools | Partial (list and board; dependencies; templates) |
| A2 | Time tracking with timesheets, **approval**, billable vs non-billable, rates | All five PSAs (K); Productive AI time capture (V) | Missing approval, billable flag and rates |
| A3 | Budgets per project or phase (fixed fee, time & materials, **retainer**) with burn and profitability | Productive, Scoro, Function Point (V); Teamwork at higher tiers (V) | Partial |
| A4 | Resource scheduling by person and role, capacity and utilization | All PSAs (V/K) | Partial (no calendar or booking) |
| A5 | Quote → contract → invoice, with line items, tax, discounts and recurring invoices | Scoro quote-to-cash (V), Function Point batch invoicing (V) | Partial (no lines or tax) |
| A6 | Accounting integration (Xero, QuickBooks; regionally Odoo or Zoho Books) | Function Point QuickBooks (V); Productive integrations (V) | Missing |
| A7 | CRM pipeline good enough for agency new business | All PSAs except Teamwork (K) | Present |
| A8 | Client access to projects (guest or client users) | Teamwork from Basics (V); Accelo portal (S) | Missing |
| A9 | Automation (triggers → actions) | All | Fixed automations only |
| A10 | AI assistant over the workspace's own data, plus agents for routine admin | Productive, Scoro, Teamwork, monday, Wrike… (V/S) | Present (unverified live) |
| A11 | Integrations: Google and Microsoft calendar and email, Slack/Teams, public API, webhooks | All (K) | Missing |
| A12 | Security baseline: SSO (upper tier), 2FA, roles, audit log, data export | All enterprise tiers (K) | Partial (audit yes; no SSO, 2FA or API) |
| A13 | Mobile-usable time entry and approvals | All (K) | Responsive web only |

## B. Executed better than average (learn from these, don't copy)

| # | Who | What they do well | Lesson for us |
| --- | --- | --- | --- |
| B1 | Productive | Profitability forecasting, scenario builder, agents that flag budget risk, missing timesheets and invoice details, with an auditable activity trail (S/V) | AI should target *money leaks* agencies already feel, and must be auditable |
| B2 | Scoro | Quote-to-cash depth; ELI drafts quotes against the catalogue and pricing rules (S) | Structured catalogues and rate cards make AI drafting reliable |
| B3 | Function Point | Tentative projects in resource forecasts; retainers and profitability by service in every plan (V) | Forecast capacity *before* the deal closes; don't gate core financials |
| B4 | Teamwork.com | Client users included cheaply; AI priced transparently at $0.01 per credit; MCP server (V/S) | Price clarity, and openness to customers' own AI tools |
| B5 | AgencyAnalytics | Per-client pricing; white-label client logins (S/K) | Value metric aligned with agency revenue (clients), not just seats |
| B6 | monday.com / Linear | Ease of use (monday), speed and keyboard-first UX (Linear) (S/K) | UX quality bar for Phase Six |
| B7 | Ziflow / Filestage | Multi-stage creative approval with named reviewers and due dates (S) | Client approval is a workflow, not a comment box |
| B8 | Odoo / Zoho | Localization: language, tax and e-invoicing for many countries (K) | Compliance is a moat in MENA; integrate or partner, don't hand-roll everything |

## C. Differentiation opportunities (credible for us, weakly served in the products studied)

| # | Opportunity | Why it is a gap | Our starting asset | Risk |
| --- | --- | --- | --- | --- |
| C1 | **Delivery-to-results loop.** One client view joining campaign performance (ads, social, web) with delivery effort, cost and margin | PSA tools have margin but not marketing results. Reporting tools have results but not cost. Agencies buy both separately ($20 per client upward for reporting, S) | Campaign entity separates ad spend from fees; profitability rules (L-15, L-16) | Data connectors are costly to build and maintain. **Buy or partner** for connectors |
| C2 | **Arabic-first, bilingual agency platform for MENA** (RTL UI, Arabic client-facing documents, EGP/SAR/AED) | No agency PSA in the study documents Arabic/RTL (—). The ERPs that do are not agency-native | Arabic UI dictionary (~900 entries), Arabic PDF pipeline | Market size unvalidated; regional willingness to pay; global players could add Arabic |
| C3 | **MENA e-invoicing readiness** (Egypt ETA, KSA ZATCA Phase 2) built into agency billing | PSAs export to accounting tools that may lack local compliance. ZATCA wave 25 deadline 1 Feb 2027 (S) | None (legacy invoices are not tax documents) | Certification effort. Prefer an accredited e-invoicing provider integration |
| C4 | **People-aware operations.** Skills, fair workload, leave as capacity, governed evaluations tied to delivery evidence | PSAs integrate with HRIS rather than reason over people data. HR suites don't see delivery | Evaluation governance (E-1…E-8), planner, skills, leave | Scope creep into full HR and payroll (see "Weak ideas" below) |
| C5 | **Governed, auditable AI.** Permission-scoped tools, proposal → human confirmation, no AI decisions on pay, scores or hiring, plus customers' own AI via a permission-respecting MCP server | Agents are common; explicit human-approval governance is a selling point for regulated or HR-sensitive data (S: Productive audit trail shows it matters) | Proposal and confirmation pattern; forbidden-tool list | Parity risk: competitors can match quickly. A differentiator only together with C4 |
| C6 | **Complete client portal:** approvals and proofing, live results (C1), invoices and payments, requests, in one branded place | Portals exist but are add-ons (Scoro, V), complained about (Accelo, S) or absent from plan lists (Productive, V) | None | Large UX surface; needs a separate identity model (Gate 1 TD-08) |
| C7 | **Predictable pricing.** AI usage included up to a fair use, with no 3–5 seat minimums | 2026 repricing and credit metering create buyer anxiety (S) | — | AI cost exposure; requires usage controls |

## D. Innovative opportunities (new value; need validation)

| # | Idea | Data required | Why it may matter |
| --- | --- | --- | --- |
| D1 | **Capacity-aware selling.** Warn sales or account managers, before a proposal is sent, when the team cannot deliver it on the proposed dates; suggest phasing | Pipeline probability, service templates (effort by role), schedules | Turns overselling, a common source of agency burnout and margin loss (Assumption), into a planned decision |
| D2 | **Scope-creep detection.** Compare requests, comments and change orders against the contracted scope and retainer allowance; propose a change order | Contract scope lines, task and request intake | Unbilled scope is a direct margin leak (Assumption) |
| D3 | **Estimate calibration.** Learn per-service and per-role estimation error from history; adjust new quotes and budgets | Historical estimates vs actuals (time records) | Moves "profitability reporting" from hindsight to foresight |
| D4 | **Retainer and client health score.** Combines utilization of the retainer, margin trend, approval cycle time, campaign results and payment behaviour | C1 data plus finance | Early churn and renewal signal for account managers |
| D5 | **Narrative client reports.** AI drafts the monthly client report: results, work delivered, next steps, from verified data, with every number traceable | C1 plus delivery records | Saves account-manager hours monthly (Assumption to measure) |
| D6 | **Pitch and proposal generator** from the service catalogue, rate cards, past similar projects and actual margins | Catalogue, history | Faster proposals priced on real cost |

## Weak ideas to challenge (should not be pursued as stated)

1. **"Build all 30 domains."** Payroll, statutory HR and a general ledger are compliance products per country. Competing with Odoo or Zoho on breadth is unwinnable for a new entrant. **Recommendation:** HR-lite (people, skills, leave as capacity, evaluations) plus integrations for payroll and accounting. Revisit per market.
2. **Head-on with ClickUp or monday on task management.** They are cheaper per seat and ship faster. Task management must be excellent but is not the reason to buy.
3. **Building our own ad-platform connectors.** Maintaining hundreds of APIs is a business in itself (Whatagraph lists 60–300+ connectors, S). Use a connector or ETL provider or a partner, and own the joined model (C1).
4. **AI as the headline.** Every competitor markets AI agents in 2026. Lead with the business outcome (margin, utilization, renewal) and present AI as the mechanism.
5. **Credits-only AI pricing.** Matching the market's metering forfeits C7.

## Validation needed before Gate 3

- **Interviews:** 15–20 agency interviews (owner, operations, account management, finance), split between MENA and outside. Test C1–C4 and D1–D2 pain severity and the current tool stack and spend.
- **Pricing evidence:** willingness-to-pay for per-user vs per-client pricing.
- **Market sizing:** count of digital and creative agencies with 10–150 staff in Egypt, KSA and UAE (data source to be selected).
- **Hands-on trials:** Productive, Scoro, Teamwork, Odoo (with EG/KSA localization) and AgencyAnalytics, to confirm the K cells of the matrix.
