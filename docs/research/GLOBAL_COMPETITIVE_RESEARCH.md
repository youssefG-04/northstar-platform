# Global competitive research — Phase Two (Gate 2)

Date: 29 November 2026. Input: Gate 1 audit ([../audit/LEGACY_PROJECT_AUDIT.md](../audit/LEGACY_PROJECT_AUDIT.md)), with Northstar, not Odoo, as the legacy system.

Companion documents: [Feature matrix](COMPETITOR_FEATURE_MATRIX.md) · [Market gaps](MARKET_GAP_ANALYSIS.md) · [Advantage strategy](COMPETITIVE_ADVANTAGE_STRATEGY.md)

## Method and confidence

| Label | Meaning | Used for |
| --- | --- | --- |
| **V — Verified** | Read on the vendor's own page during this research (29 Nov 2026) | Pricing and plan contents of Productive, Scoro, Teamwork, Accelo, Function Point; vendor release notes where cited |
| **S — Secondary** | Reported by review sites, pricing trackers or press releases found via search; figures often conflict | Most other pricing, ratings, review themes |
| **K — Product knowledge** | Analyst knowledge of the product up to mid-2026, not re-checked here | Some feature presence in the matrix. **Verify in a trial before it drives a roadmap decision** |

Limits:

- Pricing changes often. Several vendors restructured plans during 2026 (Teamwork, Wrike, Linear, ClickUp, Salesforce, HubSpot in EMEA).
- First-hand practitioner forums (Reddit) did not surface in search. Complaint themes rely on G2, Capterra and TrustRadius summaries, and on competitor-written comparisons, which are biased.
- No product was trialled hands-on. The UX observations are therefore limited to documented design principles, and the Phase Six UX research should include trials.

## 1. Market map

Agencies today assemble their operating system from five product categories. Each category solves part of the lead-to-cash lifecycle; none of the products studied covers all of it.

| Category | Products studied | Centre of gravity | Typical price (per user/month unless noted) |
| --- | --- | --- | --- |
| Agency management / PSA | Productive, Scoro, Teamwork.com, Accelo, Function Point | Projects + time + budgets + resourcing + billing | ≈$10–68 (V) |
| Work management | ClickUp, monday.com, Asana, Wrike, Linear | Tasks, views, automation, AI agents | ≈$7–25 entry–mid tiers (S) |
| CRM | HubSpot, Salesforce, Pipedrive, Zoho CRM | Pipeline, marketing and sales automation | ≈$14–550 (S) |
| ERP / suites | Odoo, ERPNext, Zoho One, Dynamics 365 | Accounting, inventory, HR, configurable everything | free self-host → $135 (S) |
| Client reporting | AgencyAnalytics, Whatagraph, Databox, Looker Studio | Marketing-performance dashboards for clients | per client or per account (S) |

Adjacent category seen repeatedly in agency stacks: **creative proofing** (Ziflow, Filestage, PageProof), which handles client approval of creative assets (S).

## 2. Agency management / PSA

### Productive (productive.io)

- **Positioning:** "all-in-one agency management" with a profitability focus. It targets digital, creative and consulting agencies.
- **Plans (V):**
  - Essential: $10/user/mo monthly, or $12 as shown on the yearly toggle. Page totals are inconsistent; see the note in the matrix.
  - Professional: $29 monthly, $25 yearly.
  - Ultimate: quote only.
  - Secondary sources add a 3-seat minimum and a 14-day trial (S).
- **Core:**
  - Resource planning and budgeting, from Essential (V).
  - Recurring budgets (retainers), and integrations including HRIS and invoicing, from Professional (S/V).
  - Revenue forecasting and a scenario builder in Ultimate (S).
- **AI:**
  - AI Assistant, and AI time tracking that fills timesheets from calendar events, on Essential (V).
  - Productive 5.0 (May 2026) introduced autonomous agents. They flag incomplete timesheets, missing invoice details and budgets at risk, and every action leaves an activity trail (S, vendor blog).
  - Productive 5.5 (Nov 2026) puts agents in Ultimate, with a choice of model and "thinking effort" (S, vendor release notes).
  - "Report Intelligence" answers metric questions in plain language.
  - The meeting notetaker is a separate paid item (V).
- **Strengths:** clean UX relative to Scoro (S); profitability and forecasting depth; fast AI shipping.
- **Weaknesses:** small review base (≈65–73 on G2, 4.6–4.7) (S). Cited cons are integrations and organization (S), plus occasional bugs (S). No client portal on the plan list (V). No HR beyond time off.

### Scoro (scoro.com)

- **Positioning:** end-to-end professional-services platform, from quote to cash to reporting.
- **Pricing (V):**
  - Priced by "combination", with a **minimum of 5 users**: Time-billing $17, Projects & Resources $29, Quote to Cash $29, End-to-end $57 per user/month.
  - 13–17% discount for annual billing (V).
  - Customer portal is a paid extra (V).
- **AI:**
  - **ELI** assistant with monthly credits: 80 per user on Standard, 120 on Enterprise; more credits are sold separately (V).
  - 2026 updates: ELI drafts quotes from context against the catalogue and pricing rules, and puts action buttons across modules (S, vendor blog).
  - An MCP server lets external assistants create and modify projects and tasks (S).
  - Specialist agents (resource planning, delivery, revenue) were announced as "being built" in April 2026 (S).
  - Scoro states it uses Claude via AWS Bedrock and OpenAI models (S).
- **Strengths:** financial depth (revenue recognition and budgeting at higher tiers (S)), and the large review base (≈489 on G2, 4.5) (S).
- **Weaknesses:**
  - Learning curve (28 G2 mentions) and a "not intuitive" UI (13) (S).
  - Perceived as expensive or heavy (S, competitor-written).
  - Support complaints are anecdotal (S).

### Teamwork.com

- **Positioning:** project management for client-services teams. Teamwork reports a G2 rating of 4.4 across 1,200+ reviews (S, vendor-cited).
- **Plans (V):**

  | Plan | Yearly | Monthly | Seats |
  | --- | --- | --- | --- |
  | Free | $0 | $0 | max 5 |
  | Basics | $9.99 | $13.99 | min 3 |
  | Accelerate | $24.99 | $29.99 | min 5 |
  | Optimize | quote | quote | contact sales |
  | Enterprise | quote | quote | contact sales |

- **Features by plan (V):**
  - Client users invited into projects from Basics.
  - Workload and role-based planning, time against budgets, and basic invoices from logged time, from Accelerate.
  - Profit by project or client, margin, tax and discounts, and AI scheduling, in Optimize.
- **AI (V):**
  - Credit allowance included with paid plans (1,000 / 2,500 / 7,500 per month), **each credit $0.01**.
  - "AI Teammates" (Scout, Flo) are role-based assistants that run defined jobs over data the user can already access (S).
  - An MCP server is available on all paid plans (S).
  - Autonomous agents were waitlisted in 2026 (S).
  - Usage-based AI credit billing was reportedly postponed to November 2026 (S).
- **Strengths:** cheapest credible agency PSA entry; client users included; transparent AI unit price.
- **Weaknesses:** financial analytics shallower than Scoro or Productive (S); can slow down with large project volume (S, competitor-written).

### Accelo

- **Positioning:** "professional services automation" for client work; retainers are a hallmark.
- **Pricing:** no public pricing. "Based on your team size and growth goals"; quote only (V).
- **Strengths:** retainer management praised (S); a client portal exists, used for tickets and requests (S); Gmail/Google Workspace and Outlook/Microsoft 365 integrations (S).
- **Weaknesses:**
  - The portal UI differs from the internal app, which draws client complaints (S).
  - Gmail sync reliability issues (S).
  - Complex retainer and expense setup; limited integrations library; needs implementation help. TechRepublic rates it 3.7/5 (S).

### Function Point

- **Positioning:** all-in-one agency management "designed for the creative industry".
- **Plans (V):** Standardize $53 or $58, and Optimize $62 or $68 per user/month. Two price sets are shown; the lower is most likely annual, which saves "over 11%".
- **Included in all plans (V):** resource forecasting by role and staff; **tentative projects** in forecasts; campaign, project and task budgeting; **retainer management**; batch invoicing; profitability by client, project and service.
- **Optimize-only:** QuickBooks integration and custom saved reports.
- **AI:** none mentioned on the pricing page (V).
- **Strengths:** the closest functional match to creative agencies' financial and resourcing model.
- **Weaknesses:** highest per-seat price in the group; no visible AI; ageing perception (K).

## 3. Work management

| Product | Pricing (S) | AI direction 2026 (S) | Relevance to agencies | Weakness for agencies |
| --- | --- | --- | --- | --- |
| **ClickUp** | Unlimited from ≈$7; Brain AI add-on ≈$9 per seat **on every paid member**. A new lineup observed in Oct 2026 (Core $9/$12, Business $17/$25, MAX $100/$120) with AI built in; changes for existing workspaces no earlier than Jan 2027 | AI bundled into new plans | Very common agency PM tool | G2 cons: missing features (2,040 mentions), learning curve (1,753); admin, permission and custom-field gating at higher tiers. No native invoicing or profitability (K) |
| **monday.com** | Basic $9, Standard $12, Pro $19 per seat yearly; **3-seat minimum**; free for 2 seats. AI credits 1,000 / 2,000 / 3,000 per month bundled; new purchase model from 6 May 2026 | Sidekick (main AI entry point), Magic (natural-language workflows), Vibe (app builder), Agents. In May 2026 announced a platform rebuild around "people and agents", with connectors to Claude, Copilot and ChatGPT | Ease of use; marketing templates | Missing features (1,681 G2 mentions); finance and billing need add-ons or other tools (K) |
| **Asana** | Starter $10.99, Advanced $24.99 yearly | AI Studio with credits per billing account | Resource management, approvals, proofing, time tracking on Advanced | Not built for billing or agency financials (K) |
| **Wrike** | Team $10, Business $25; Pinnacle and Apex quote only (restructured Jan 2026) | AI agents launched Jan 2026 (triggers, chaining), expanded Apr 2026; usage quotas with 12k-action packs | Strong proofing and approval heritage (K); utilization dashboards in Pinnacle | Complexity; annual-only on higher tiers (S) |
| **Linear** | Basic ≈$10, Business ≈$16 | Agent platform and MCP on all plans; metered AI credits for agent coding sessions and Loops | Benchmark for speed and keyboard-first UX | Built for software teams, not client services (K) |

**Takeaway:** work-management tools compete on breadth, ease and AI agents, and price low per seat. They push agencies to bolt on time, budget, billing and client-reporting tools. That bolt-on cost is the opening for an agency-native product. It also caps what we can charge for task management alone.

## 4. CRM

| Product | Pricing (S) | AI (S) | Agency relevance | Note |
| --- | --- | --- | --- | --- |
| **HubSpot** | Starter ≈$20 per seat (promotions ≈$7); Professional ≈$90 yearly / $100 monthly; Enterprise $150; onboarding fees $1,500 (Pro) / $3,500 (Ent); credits 500 / 3,000 / 5,000 | Breeze agents. The customer agent costs ≈50 credits (≈$0.50) per resolved conversation since Apr 2026 | Many agencies are HubSpot partners and resell or implement it | Strong CRM and marketing UX. Delivery and billing are out of scope. Reported EMEA move to seats plus credit pool (single source) |
| **Salesforce Sales Cloud** | 2026 editions: Starter $25, Pro $100, Core $195, Advanced $395, Max $550 | Agentforce; Max includes the full AI suite; Agentforce for Sales ≈$25 add-on | Enterprise agencies, holding groups | Cost and complexity are prohibitive for SMB agencies |
| **Pipedrive** | Lite $14 → Ultimate $79 per seat yearly (official for those two); middle tiers conflict | AI deal scoring (Premium), "Now with AI" on Ultimate | Simple sales pipeline popular with small agencies | Many add-ons (calling, automation, AI routing) |
| **Zoho CRM** | Standard $14, Professional $23, Enterprise $40, Ultimate $52 yearly | Zia (not confirmed in this research) | Price-sensitive markets, including MENA | Part of the Zoho One suite (below) |

**Takeaway:** a CRM is a commodity that agencies already own. Our CRM must be good enough for agency sales (lead → proposal → contract), with an integration path to HubSpot or Pipedrive rather than a head-on CRM fight.

## 5. ERP and suites

| Product | Pricing (S) | Agency relevance | Strengths | Weaknesses |
| --- | --- | --- | --- | --- |
| **Odoo** | Standard ≈$31.10 yearly (first-year promo ≈$24.90), all apps; Custom $46.70–$76.20 (conflicting; possible increase on 31 Oct 2026). Regional prices differ. AI partly consumption-based ("in-app purchases"); agentic AI listed under Custom | Project, timesheet, invoicing, HR, payroll and accounting in one; country localizations (K: includes Egypt and Saudi e-invoicing modules — **verify**) | Breadth, low licence cost, open-source community edition | Implementation is the real cost (one partner argues licence ≈20% of budget). Generic UX, not agency-native. RTL relies partly on add-ons (community "backend_rtl" module seen) |
| **ERPNext / Frappe** | Open source; self-host free; Frappe Cloud is compute-priced; support is a separate purchase | Projects, timesheets, HR (Frappe HR), accounting | No licence cost; full source | DIY implementation; agency workflows need customization |
| **Zoho One** | All-employee $37 per employee/month yearly (every employee must be licensed); flexible ≈$90 per user (unconfirmed) | 45+ apps: CRM, Books, People, Projects… | Price and breadth; MENA presence (K) | Many apps stitched together; not agency-native |
| **Dynamics 365 Project Operations** | $135 per user/month yearly; Copilot credits sold separately (pay-as-you-go) | Large professional-services firms | Enterprise PSA depth, Microsoft stack | Price and implementation; overkill for SMB agencies |

**Takeaway:** ERPs win on breadth and compliance (accounting, payroll, localization), and lose on agency-specific UX and time-to-value. We should **integrate with accounting** (and possibly Odoo or Zoho Books) rather than rebuild a general ledger. MENA e-invoicing still needs a plan (see the gap analysis).

## 6. Client reporting

| Product | Pricing (S) | Model | Note |
| --- | --- | --- | --- |
| **AgencyAnalytics** | $20 per client/month yearly (≈$25 monthly); volume pricing from 25 clients | Per client; white-label; AI tracker add-on (beta) | Price scales with client count, not staff |
| **Whatagraph** | Max ≈$812–1,118/month yearly; Prime quote only; free and Go plans dropped mid-2026 | Priced on data sources | Premium positioning; BigQuery transfers on Prime |
| **Databox** | From ≈$71–79/month; agency plan with 4 clients and 20 sources, plus client packs | Per client pack and sources | AI credits move to per-usage pricing after early access |
| **Looker Studio** | Free; Pro ≈$9 per user per project/month; 600–800+ partner connectors, mostly paid (≈$19–79/month typical) | Free BI plus paid connectors | Agencies' default free option; connector cost and maintenance burden |

**Takeaway:** client reporting is a separate purchase (often $20 per client or several hundred dollars a month). It is **disconnected from delivery effort and profitability**. None of the reporting tools knows what a client costs to serve, and none of the PSA tools studied shows the client's marketing results. This is the clearest structural gap; see the gap analysis.

## 7. Cross-market trends (2026)

1. **AI agents are now table stakes.** Productive, Scoro, Teamwork, monday, Wrike, Linear, HubSpot, Salesforce and Odoo all shipped or announced agents in 2026 (S). An AI assistant no longer differentiates; *trustworthy* AI that acts on financial and people data might.
2. **Credit-metered AI pricing.** monday, Teamwork ($0.01 per credit), HubSpot, Asana, Wrike action packs, Linear, Scoro ELI and Dynamics Copilot all meter AI (S/V). Buyers face unpredictable AI bills, which is a pricing-design opportunity.
3. **MCP servers.** Teamwork, Scoro, Linear and monday's connectors let external assistants (Claude, ChatGPT, Copilot) operate inside the product (S). Exposing our data safely to customers' own AI is becoming expected.
4. **Seat minimums and plan gating** (monday 3; Teamwork 3 or 5; Scoro 5) and repricing churn in 2026. Small agencies feel penalized (S).
5. **Regulatory e-invoicing in MENA:**
   - **Egypt:** B2B e-invoicing under ETA uses real-time clearance with signed JSON/XML. The VAT threshold drops to EGP 250,000, with newly in-scope businesses registering by 31 Mar 2026 (S).
   - **Saudi Arabia:** ZATCA Phase 2 wave 25 covers turnover above SAR 187,500, with a deadline of 1 Feb 2027 (S, ZATCA/KPMG).

   Any finance module sold in these markets must issue compliant invoices or integrate with a provider that does.

## Sources

Agency PSA (V = vendor page):

- [Productive pricing (V)](https://productive.io/pricing/)
- [Scoro pricing (V)](https://www.scoro.com/pricing/)
- [Teamwork.com pricing (V)](https://www.teamwork.com/pricing/)
- [Accelo pricing (V)](https://www.accelo.com/pricing/)
- [Function Point pricing (V)](https://functionpoint.com/pricing)
- Productive:
  - [AI features review](https://thedigitalprojectmanager.com/productivity/productive-ai-features/)
  - [release notes](https://productive.io/whats-new)
  - [July 2026 release](https://productive.io/product-update/july-2026/)
  - [G2 Productive vs Scoro](https://www.g2.com/compare/productive-vs-scoro)
  - [DPM Scoro vs Productive](https://thedigitalprojectmanager.com/tools/scoro-vs-productive/)
- Scoro:
  - [Scoro ELI](https://scoro.com/ai)
  - [Scoro 26.4 update](https://www.scoro.com/blog/scoro-version-update-26-4)
  - [ERPResearch Scoro tiers](https://erpresearch.com/erp-add-ons/professional-services/scoro/pricing)
- Teamwork:
  - [AI Teammates](https://www.teamwork.com/blog/ai-teammates/)
  - [MCP server](https://netlify.teamwork.com/blog/mcp-server)
  - [PricingSaaS Q1 2026 diff](https://pricingsaas.com/companies/teamwork/diffs/2026Q1)
- Accelo:
  - [TrustRadius](https://www.trustradius.com/products/accelo)
  - [Capterra reviews](https://www.capterra.com/p/135686/Accelo/reviews/)
  - [TechRepublic review](https://www.techrepublic.com/article/accelo-review/)
- Cross-tool comparisons:
  - [Teamwork: Productive alternatives (competitor-written)](https://www.teamwork.com/blog/productive-alternatives/)
  - [Teamwork: Scoro alternatives (competitor-written)](https://www.teamwork.com/blog/scoro-alternatives/)
  - [Resident resource guide](https://resident.com/amp/story/resource-guide/2026/03/18/6-agency-management-software-that-track-profit-while-you-work)
  - [Float agency software](https://float.com/resources/agency-management-software)

Work management:

- ClickUp:
  - [ClickUp pricing (eesel)](https://www.eesel.ai/blog/clickup-pricing)
  - [ClickUp new plans (gravity.fast)](https://gravity.fast/blog/clickup-pricing-explained/)
  - [ClickUp help: new plans](https://help.clickup.com/hc/en-us/articles/42972527662359-New-plans-and-pricing-options)
- monday.com:
  - [monday pricing](https://monday.com/pricing)
  - [monday AI pricing model](https://support.monday.com/hc/en-us/articles/35277848309394-The-pricing-model-for-monday-AI-portfolio)
  - [monday AI platform press release](https://ir.monday.com/news-and-events/news-releases/news-details/2026/monday-com-Goes-All-In-on-AI-From-Work-Management-Platform-to-AI-Work-Platform/default.aspx)
  - [monday AI 2026 community post](https://community.monday.com/t/ai-2026-what-s-new-and-what-s-coming/123164)
- Asana:
  - [Asana pricing](https://asana.com/pricing.md)
  - [Gend Asana pricing](https://www.gend.co/blog/asana-pricing)
- Wrike:
  - [Wrike comparison table](https://www.wrike.com/comparison-table/)
  - [ClickUp's Wrike review](https://clickup.com/learn/topic/project-management/tools/wrike/)
- Linear:
  - [Linear pricing](https://linear.app/pricing.md)
  - [Linear plan changes](https://linear.app/docs/changes-to-linears-pricing-plans)
- Reviews: [G2 ClickUp vs monday](https://www.g2.com/compare/clickup-vs-monday-com)

CRM:

- HubSpot:
  - [HubSpot pricing (eesel)](https://www.eesel.ai/blog/hubspot-pricing)
  - [HubSpot AI pricing](https://www.eesel.ai/blog/hubspot-ai-pricing)
  - [PricingSaaS HubSpot](https://pricingsaas.com/companies/hubspot?history=2)
  - [Hublead new pricing](https://www.hublead.io/blog/hubspot-new-pricing)
- Salesforce:
  - [Salesforce editions 2026](https://www.salesforce.com/news/stories/salesforce-simplifies-editions-2026/)
  - [Salesforce sales pricing](https://www.salesforce.com/sales/pricing/)
- Pipedrive:
  - [Pipedrive plans](https://www.pipedrive.com/en/plans)
  - [Zeeg Pipedrive pricing](https://zeeg.me/en/blog/post/pipedrive-pricing)
- Zoho:
  - [Zeeg Zoho CRM pricing](https://zeeg.me/en/blog/post/zoho-crm-pricing)
  - [Cloudwards Zoho One](https://www.cloudwards.net/zoho-one-pricing/)

ERP:

- Odoo:
  - [Odoo pricing](https://odoo.com/pricing)
  - [Activepieces Odoo 2026](https://www.activepieces.com/blog/odoo-pricing-2026-plans-hosting-and-implementation)
  - [Octura cost of Odoo](https://octurasolutions.com/resources/the-honest-cost-of-odoo-in-2026-why-the-license-is-only-20-percent-of-the-budget)
  - [Odoo backend_rtl module](https://apps.odoo.com/apps/modules/18.0/backend_rtl)
- ERPNext / Frappe:
  - [Frappe Cloud pricing docs](https://docs.frappe.io/cloud/pricing.md)
  - [Frappe pricing FAQ](https://frappe.io/handbook/pricing-faqs.md)
- Dynamics 365:
  - [Dynamics 365 Project Operations pricing](https://www.microsoft.com/en-us/dynamics-365/products/project-operations/pricing)
  - [o365hq D365 PO licensing](https://o365hq.com/blog/dynamics-365-project-operations-licensing-and-pricing-2026)

Reporting:

- AgencyAnalytics:
  - [AgencyAnalytics pricing](https://www.agencyanalytics.com/pricing)
  - [Coupler AgencyAnalytics](https://blog.coupler.io/agencyanalytics-pricing/)
- Whatagraph:
  - [Whatagraph review (vendor)](https://whatagraph.com/reviews/whatagraph)
  - [Databox Whatagraph review](https://databox.com/whatagraph-review)
- Databox: [DashThis Databox review](https://dashthis.com/alternatives/databox/)
- Looker Studio:
  - [Google Data Studio](https://cloud.google.com/data-studio)
  - [Swydo Looker Studio pricing](https://swydo.com/blog/looker-studio-pricing/)

Proofing:

- [Ziflow for agencies](https://www.ziflow.com/agencies)
- [Playbook client approval software](https://www.playbook.com/blog/client-approval-software-for-creative-teams/)

Regulation:

- Egypt:
  - [Basware Egypt](https://www.basware.com/en/compliance-map/egypt)
  - [Avalara Egypt](https://www.avalara.com/us/en/vatlive/country-guides/africa-and-middle-east/egypt-vat/egyptian-e-invoicing.html)
  - [Cygnet Egypt](https://www.cygnet.one/eg/products/e-invoicing/)
- Saudi Arabia:
  - [ZATCA wave 25](https://zatca.gov.sa/en/MediaCenter/News/Pages/Wave25-E-invoicing.aspx)
  - [KPMG Saudi wave](https://kpmg.com/us/en/taxnewsflash/news/2026/07/saudi-arabia-e-invoicing-mandatory-for-taxpayers-with-revenue-above-sar-187500.html)
