# Competitor feature matrix

Legend:

| Mark | Meaning |
| --- | --- |
| ● | Native |
| ◐ | Partial, higher tier only, separate paid add-on, or a sibling product from the same vendor |
| ○ | Absent, or via third-party integration only |
| — | Not found in the sources reviewed (unverified, not proven absent) |

Basis of each cell:

| Marker | Basis |
| --- | --- |
| ᵛ | Verified on the vendor's page, 29 Nov 2026 |
| ˢ | Secondary source (review site, pricing tracker, vendor blog) |
| no marker | Product knowledge as of mid-2026 (**K**) |

**K cells must be confirmed in trials before they drive roadmap decisions.** Sources for ᵛ/ˢ cells are listed in [GLOBAL_COMPETITIVE_RESEARCH.md](GLOBAL_COMPETITIVE_RESEARCH.md#sources). The Northstar legacy column is verified from the Gate 1 audit.

## 1. Agency management / PSA vs. the Northstar legacy

| Capability | Productive | Scoro | Teamwork.com | Accelo | Function Point | Northstar (legacy) |
| --- | --- | --- | --- | --- | --- | --- |
| Entry price per user/mo | $10–12ᵛ | $17ᵛ (min 5 users) | $9.99ᵛ yearly (min 3) | Quote onlyᵛ | $53ᵛ | n/a |
| CRM pipeline | ● | ● | ◐ | ● | ◐ | ● |
| Quotes / estimates | ● | ●ᵛ | ◐ | ● | ● | ● (versions + approval) |
| Proposal e-signature | — | — | — | — | — | ○ |
| Projects & tasks | ● | ● | ● | ● | ● | ● |
| Resource scheduling | ●ᵛ | ●ᵛ | ●ᵛ (Accelerate) | ● | ●ᵛ (incl. tentative projects) | ◐ (capacity, no calendar) |
| Time tracking | ● (AI auto-fillᵛ) | ● | ● | ● | ● | ● (manual records) |
| Timesheet approval | ● | ● | ● | ● | ● | ○ |
| Budgets & profitability | ●ᵛ | ●ᵛ | ◐ᵛ (profit in Optimize) | ● | ●ᵛ | ◐ (profit only when evidence is complete) |
| Retainers / recurring budgets | ●ˢ | ● | ◐ˢ (top tier) | ●ˢ | ●ᵛ | ○ |
| Revenue forecasting | ◐ˢ (Ultimate) | ◐ˢ (higher tiers) | ◐ᵛ (Optimize) | ● | ● | ◐ (pipeline-weighted) |
| Invoicing | ● | ●ᵛ | ◐ᵛ (basic from time) | ● | ●ᵛ (batch) | ◐ (no lines, no tax) |
| MENA tax e-invoicing (ETA / ZATCA) | — | — | — | — | — | ○ |
| Accounting ledger | ○ (Xero/QBO) | ○ | ○ | ○ | ○ᵛ (QuickBooks integration) | ○ |
| Expenses / vendor bills | ● | ● | ◐ | ● | ● | ◐ (intake, no payment) |
| HR records, leave | ◐ (time off) | ◐ | ◐ | — | ◐ | ● |
| Payroll | ○ | ○ | ○ | ○ | ○ | ◐ (calculator) |
| Performance evaluation | ○ | ○ | ○ | ○ | ○ | ● (governed) |
| Recruitment | ○ | ○ | ○ | ○ | ○ | ● |
| Client portal / client users | —ᵛ (not in plan list) | ◐ᵛ (paid add-on) | ●ᵛ (Basics) | ●ˢ (UI complaints) | — | ○ |
| Creative proofing | — | — | ◐ | — | ◐ | ◐ (internal review only) |
| Client marketing-performance reporting | ○ | ○ | ○ | ○ | ○ | ◐ (manual campaign metrics) |
| Automation builder | ● | ● | ● | ● | ◐ | ◐ (fixed automations) |
| AI assistant | ●ᵛ | ●ᵛ (credits) | ●ᵛ (credits, $0.01 each) | — | ○ᵛ (none listed) | ● (live provider unverified) |
| AI agents that act | ●ˢ (Ultimate, audit trail) | ◐ˢ (actions; specialist agents planned) | ◐ˢ (teammates; agents waitlisted) | — | ○ | ◐ (proposal + confirmation) |
| MCP server | — | ●ˢ | ●ˢ | — | — | ○ |
| Arabic UI / RTL | — | — | — | — | — | ● |
| Public API | ● | ● | ● | ● | ● | ○ |
| SSO | ◐ | ◐ˢ (Enterprise) | ◐ | ◐ | — | ○ |

## 2. Work management and CRM

| Capability | ClickUp | monday.com | Asana | Wrike | Linear | HubSpot | Salesforce | Pipedrive | Zoho CRM |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Entry paid price per user/mo | ≈$7ˢ (new lineup $9ˢ) | $9ˢ (min 3) | $10.99ˢ | $10ˢ | ≈$10ˢ | ≈$20ˢ (promotions lower) | $25ˢ | $14ˢ | $14ˢ |
| CRM pipeline | ◐ | ◐ (monday CRM) | ○ | ○ | ○ | ● | ● | ● | ● |
| Quotes / proposals | ○ | ◐ | ○ | ○ | ○ | ● | ● (CPQ) | ◐ˢ (Smart Docs) | ● |
| Projects & tasks | ● | ● | ● | ● | ● | ◐ | ◐ | ◐ (add-on) | ○ (Zoho Projects) |
| Resource / workload | ◐ | ◐ | ●ˢ (Advanced) | ●ˢ (Business) | ○ | ○ | ○ | ○ | ○ |
| Time tracking | ● | ◐ | ●ˢ | ●ˢ | ○ | ○ | ○ | ○ | ○ |
| Budgets / profitability | ○ | ◐ | ◐ | ◐ | ○ | ○ | ○ | ○ | ○ |
| Invoicing | ○ | ○ | ○ | ○ | ○ | ◐ (Commerce Hub) | ◐ (Revenue Cloud) | ○ | ◐ (Zoho Books) |
| Guest / client access | ● | ● | ● | ● | ◐ | ● (customer portal) | ● (Experience Cloud) | ○ | ● (portals) |
| AI agents | ●ˢ | ●ˢ | ●ˢ (AI Studio) | ●ˢ | ●ˢ | ●ˢ (Breeze) | ●ˢ (Agentforce) | ◐ˢ | ◐ (Zia) |
| AI pricing model | Add-on per seat, or bundledˢ | Credits bundled + purchaseˢ | Credits per accountˢ | Action quotas + packsˢ | Metered creditsˢ | Creditsˢ | Edition / add-onˢ | Tier-gatedˢ | Tier-gated |
| MCP / external AI connectors | — | ●ˢ | — | — | ●ˢ | — | — | — | — |
| Arabic UI / RTL | — | — | — | — | — | — | ● | — | ● |

## 3. ERP suites and client reporting

| Capability | Odoo | ERPNext | Zoho One | D365 Project Ops | AgencyAnalytics | Whatagraph | Databox | Looker Studio |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Price basis | ≈$31ˢ/user (Standard, all apps) | Free self-host; compute-priced cloudˢ | $37ˢ per employee (all-employee) | $135ˢ/user | $20ˢ per client | ≈$812–1,118ˢ/month | from ≈$71–79ˢ/month | Free; Pro ≈$9ˢ |
| CRM, quotes, e-sign | ● (Odoo Sign) | ● | ● | ● (with Sales) | ○ | ○ | ○ | ○ |
| Projects, timesheets, planning | ● | ● | ● | ● | ○ | ○ | ○ | ○ |
| Invoicing + accounting | ● | ● | ● (Books) | ● (with Finance) | ○ | ○ | ○ | ○ |
| MENA e-invoicing | ● (EG/KSA localization; **verify**) | ◐ (community apps) | ◐ (KSA in Books; EG —) | — | ○ | ○ | ○ | ○ |
| HR, leave, payroll | ● (localized) | ● (Frappe HR) | ● / ◐ (payroll per country) | ◐ | ○ | ○ | ○ | ○ |
| Client portal | ● | ● | ● | ◐ | ● (white-label) | ◐ (shared links) | ◐ˢ (client sub-accounts) | ◐ (shared reports) |
| Marketing-data connectors | ○ | ○ | ◐ | ○ | ● | ●ˢ (60–300+, disputed) | ● | ◐ˢ (Google free; partners mostly paid) |
| AI | ◐ˢ (consumption-based) | — | ◐ (Zia) | ●ˢ (Copilot credits) | ◐ˢ (beta add-on) | — | ◐ˢ (credits) | — |
| Arabic UI / RTL | ● (verify quality) | ● | ● | ● | — | — | — | — |
| Agency-native UX | ○ | ○ | ○ | ○ | ● (for reporting) | ● (for reporting) | ◐ | ○ |

## 4. Reading the matrix

1. **No product covers lead → delivery → profitability → client-performance reporting**, as far as the sources reviewed show:
   - PSA tools stop at internal profitability.
   - Reporting tools stop at marketing results.
   - Suites cover finance and HR but are not agency-native.
2. **The legacy's unusual strengths are rare among agency PSAs:** Arabic/RTL, governed evaluations, recruitment and HR depth. They are common, however, in ERPs (Odoo, Zoho, ERPNext), which also cover payroll and localization.
3. **The legacy's weaknesses are the market's basics:** timesheet approval, retainers, invoice lines and tax, client portal, public API, SSO and automation builder.
4. **AI parity is moving fast.** An assistant plus agents plus MCP is becoming standard across categories within 2026.
