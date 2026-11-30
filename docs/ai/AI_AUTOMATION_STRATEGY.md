# AI and automation strategy — Phase Seven

**Scope:** this phase evaluates the 14 opportunities named in the brief, plus four carried from earlier gates (document intake, scope-creep detection, estimate calibration, capacity-aware selling). Each is evaluated against the brief's nine criteria.

**Ground rules** (from the approved gates):

- AI acts only through permission-checked tools and **proposals that a human confirms** (SOD-6, ADR-0015).
- It never decides pay, evaluations, appeals, hiring, termination, invoices, payments or credit notes.
- It is **off by default per tenant**, because processing may cross borders (Gate 4).

**The brief warns against AI for marketing purposes alone.** So every candidate is first checked for whether a **non-LLM method** (rules, arithmetic, statistics) solves it better. Several do, and are classified that way. They can still be explained in plain language by the assistant.

**Pricing** comes from the Claude API list prices, fetched 30 Nov 2026. Costs come from [cost_model.py](cost_model.py). Governance, evaluation and model-usage rules are in [AI_GOVERNANCE_AND_EVALUATION.md](AI_GOVERNANCE_AND_EVALUATION.md).

## 1. Decision summary

**Method** legend:

| Code | Method |
| --- | --- |
| **LLM** | Language model (Claude) |
| **STAT** | Statistical model trained on the tenant's own history |
| **RULE** | Deterministic rules and arithmetic |
| **ENG** | Workflow engine (no AI) |

| # | Opportunity | Method | Verdict | Release | Why |
| --- | --- | --- | --- | --- | --- |
| F1 | AI business assistant | LLM + tools | **Build** | R1 | Natural-language access to scoped data; the legacy design was proven against a mocked provider |
| F2 | AI-generated proposals | LLM (draft) + RULE (pricing) | **Build** | R2 | Drafting scope and terms is language work; prices and totals stay deterministic |
| F3 | AI-generated client reports | LLM (narrative) + RULE (numbers) | **Build** | R2 | Saves account-manager hours monthly (J10); numbers come from read models |
| F4 | Project risk detection | RULE → STAT, with LLM explanation | **Build** | R1 rules / R3 statistical | Signals are computable; an LLM only explains them |
| F5 | AI workload forecasting | RULE (capacity math) + STAT (calibration) | **Build, non-LLM** | R1 / R3 | Forecasting is arithmetic plus estimate-error calibration |
| F6 | AI task recommendations (who should do it) | STAT/RULE scoring + LLM rationale | **Build** | R3 | The legacy allocation scoring (skill, capacity, fairness) is transparent; it improves with calibration |
| F7 | AI sales forecasting | STAT (calibrated stage-conversion and slippage) | **Build, non-LLM** | R3 | Needs history; an LLM adds nothing to probability calibration |
| F8 | Scope-creep detection | LLM classification + RULE (allowance) | **Build** | R3 | Matching free-text requests to contracted scope is language work |
| F9 | AI profitability insights | RULE (read models) + LLM explanation | **Build** | R1 (explanations via F1) | Margin maths is deterministic; the "why" is narrative |
| F10 | AI client-communication assistance | LLM (draft) | **Build, limited** | R2 | Drafts in Arabic and English; a human always sends. Must not become a generic writing tool |
| F11 | Automated task creation | LLM (brief → task breakdown) + templates | **Build** | R2 | Proposals only; templates do most of the work |
| F12 | Financial anomaly detection | RULE + STAT | **Build, non-LLM** | R2 | Duplicates, outliers and policy breaches are precise checks; an LLM would add false positives |
| F13 | Smart approval workflows | ENG (policy thresholds, delegation, SLA) | **Build, no AI** | R1 | Approval routing must be deterministic and auditable |
| F14 | Intelligent reminders | RULE + light STAT (send-time and escalation) | **Build, non-LLM** | R1 / R3 | Rules first; learn the best timing later |
| F15 | Document intake (legacy carry-over) | LLM (vision + extraction), RULE validation | **Build** | R2 | Receipts, vendor bills and briefs; drafts only, with human review |
| F16 | Predictive resource planning (estimate calibration, capacity-aware selling) | STAT + RULE | **Build, non-LLM** | R3 | Differentiators D1 and D3 from Gate 2; no LLM required |
| — | AI scoring of people performance or hiring | — | **Reject** | — | Prohibited by policy (E-8, SOD-6) and a legal risk |
| — | Autonomous agents that execute without confirmation | — | **Reject** | — | Contradicts SOD-6 and the product principles |

**Outcome:** only 8 of the 18 items need an LLM. The rest are rules, statistics or workflow, which are cheaper, more accurate and explainable. This is the honest answer to the brief's warning against AI for marketing purposes alone.

## 2. Feature evaluations

Each card follows the brief's nine criteria. Accuracy targets are **acceptance thresholds** that must be met on an evaluation dataset before release (governance doc §3). Costs are for the reference tenant (45 staff, 30 clients) on Claude Opus 5.5, from `cost_model.py` scenario A.

### F1 — AI business assistant (R1)

| Criterion | Definition |
| --- | --- |
| Business problem | Answers are scattered across modules. Owners, ops and account managers waste time building ad-hoc views ("which clients are over allowance and late on approvals?") |
| Required data | Everything the user may see, through **scoped read tools**: projects, tasks, bookings, time, agreements, invoices, read models, people (masked by class) |
| Model / integration | Claude Opus 5.5 with tool use (`tool_choice: auto` + `strict: true` tools); adaptive thinking; effort tuned per route; prompt caching on system and tool definitions (ADR-0015) |
| Input → output | A question plus page context → an answer with **facts, calculations, predictions, recommendations and sources**, plus optional **proposal cards** (dry-run diffs) |
| Accuracy expectation | Factual answers: ≥ 95% correct on the golden set (governance §3). Every number traceable to a tool result (100%, enforced by checking the output schema). Refusal or "I can't find that" instead of guessing when data is missing |
| Human approval | Every write is a proposal; the same user confirms within 24 h, and it executes with their rights |
| Privacy | Tenant opt-in; minimization; `COMP` and `HLTH` never sent unless the user holds the class and the question requires it; no training on data (contract); cross-border disclosure |
| Operating cost | **≈ $177 per month** for 900 conversations (83% of all AI cost); ≈ $0.20 per conversation |
| Expected impact | Faster decisions; replaces most "can you pull a report" requests. Measure: weekly active AI users, answer acceptance, time-to-answer in U-tests |

### F2 — AI-generated proposals (R2)

| Criterion | Definition |
| --- | --- |
| Business problem | Proposals are built from memory and old decks; inconsistent scope text, slow turnaround (P4) |
| Required data | Opportunity notes, selected services and their effort templates, the rate card, similar past proposals and agreements (same tenant), client language |
| Model / integration | Claude Opus 5.5 for the **text** (scope description, deliverables, assumptions, exclusions) in Arabic and/or English. **Lines, prices, discounts and tax are produced by the pricing engine, never by the model** |
| Input → output | Opportunity + services → a draft proposal: lines from the catalogue plus a narrative draft, then shown in the builder (S-24) |
| Accuracy expectation | 0 price or total errors (by construction). Scope text: ≥ 4/5 average rating from sales reviewers on the evaluation set; ≤ 5% drafts with a factual mismatch to the selected services |
| Human approval | The draft is never sent automatically; the normal approval flow applies (L-6, L-7) |
| Privacy | Uses only same-tenant history; client names are not sent to other tenants or used for training |
| Operating cost | ≈ $5 per month |
| Expected impact | Proposal build time from about 1 h to ≤ 10 min (J2 target); more consistent scope reduces later scope creep |

### F3 — AI-generated client reports (R2)

| Criterion | Definition |
| --- | --- |
| Business problem | Monthly reports take about a day per client (P3 assumption); results are disconnected from the work delivered |
| Required data | Results read model (metrics vs goals), approved deliverables and tasks, change orders, next-period plan |
| Model / integration | Claude Opus 5.5 writes the narrative from **structured inputs**; numbers are inserted by template from the read models. Month-end drafting runs through the **Batch API** (50% discount), so drafts are ready the next morning |
| Input → output | Client and month → a report draft (sections: results, work delivered, insights, next steps) with citations to records |
| Accuracy expectation | 0 hallucinated numbers: a numeric-consistency checker compares every number in the text to the source. ≥ 4/5 account-manager rating; ≤ 10% of drafts needing major rewrites after the first month of tuning |
| Human approval | An account manager reviews and **publishes**; AI cannot publish (SOD-6) |
| Privacy | Client results data plus delivery data only; no staff personal data |
| Operating cost | ≈ $4 per month (batch) |
| Expected impact | Preparation time drops to ≤ 1 h per client (J10); better retention through clear value reporting (Gate 2 pillar 1) |

### F4 — Project risk detection (R1 rules → R3 statistical)

| Criterion | Definition |
| --- | --- |
| Business problem | Projects slip without warning; PMs notice too late |
| Required data | Task due dates and status, dependencies, bookings vs remaining estimate, budget burn, approval cycle times, leave in the team |
| Model / integration | **R1 rules** (legacy logic generalized): overdue critical path; remaining estimate > available booked capacity before the deadline; burn > progress + 15 percentage points; client approvals pending > SLA. **R3 statistical:** a gradient-boosted classifier per tenant (once ≥ 50 closed projects exist) predicting "slips > 7 days". **LLM only explains** the drivers in plain language (weekly batch) |
| Input → output | Project → risk level, drivers and a suggested mitigation (as a proposal, e.g. reassign or rebook) |
| Accuracy expectation | Rules: precision ≥ 70% on a backtest of pilot history (flagged projects that actually slipped). Statistical model: ships only if it beats the rules on AUC by ≥ 0.05 in backtest |
| Human approval | Alerts only; mitigations are proposals |
| Privacy | Internal operational data; no personal data beyond assignment |
| Operating cost | Rules: negligible. Explanations ≈ $3 per month (batch) |
| Expected impact | Earlier intervention; fewer late deliveries. Measure the share of slipped projects that were flagged ≥ 7 days earlier |

### F5 — Workload forecasting (R1 arithmetic, R3 calibration)

| Criterion | Definition |
| --- | --- |
| Business problem | Ops cannot see next month's crunch until it happens |
| Required data | Capacity profiles (schedules, holidays, approved leave), confirmed bookings, tentative demand from the pipeline × probability, remaining task estimates |
| Model / integration | **Arithmetic:** weekly capacity − confirmed load, shown separately from probability-weighted tentative load (legacy rule). **R3:** apply an estimate-calibration factor per service and role (F16) |
| Input → output | Team, role and weeks → utilization forecast bands and shortfalls by role |
| Accuracy expectation | 4-week-ahead confirmed-load forecast within ±15% of actual logged hours for ≥ 80% of team-weeks (measured after 3 months of pilot data) |
| Human approval | Information only |
| Privacy | Capacity is derived from schedules and leave **status**, never leave reason (`HLTH`) |
| Operating cost | Negligible (SQL and read models) |
| Expected impact | Fewer overload weeks; better hiring and freelancer decisions |

### F6 — Task recommendations / allocation (R3)

| Criterion | Definition |
| --- | --- |
| Business problem | Leads assign by habit; unfair load; skill mismatches |
| Required data | Task required skills, skill assessments (unknown ≠ zero), capacity, current load, past quality on similar tasks |
| Model / integration | Transparent scoring, from the legacy planner's 55% skill / 30% capacity / 15% specialization weights, **recalibrated per tenant** against accepted vs overridden recommendations. An LLM writes the rationale (via F1) |
| Input → output | Task → top-3 candidates with reasons and fairness impact |
| Accuracy expectation | Top-3 contains the person the lead actually chose in ≥ 70% of cases (backtest); no recommendation exceeds 100% capacity |
| Human approval | The lead assigns; a recommendation is a proposal |
| Privacy | Uses skills and capacity, **not** compensation or performance scores (anti-bias rule: evaluation results are not inputs) |
| Operating cost | Negligible |
| Expected impact | Fairer workload (measured by utilization variance within a team ↓), faster assignment |

### F7 — Sales forecasting (R3)

| Criterion | Definition |
| --- | --- |
| Business problem | Weighted pipeline uses stage probabilities nobody calibrated; forecasts miss |
| Required data | Opportunity stage history, close dates, slippage, outcomes, owner, service mix; forecast snapshots (legacy) |
| Model / integration | **Statistical:** empirical stage-to-win conversion and time-to-close per tenant (Bayesian shrinkage toward the cross-industry default when data is thin); a slippage model |
| Input → output | Period → forecast with an interval, plus deal-level risk flags ("expected close passed twice") |
| Accuracy expectation | Monthly won-value forecast within ±20% for ≥ 70% of months after 6 months of history; the interval covers the actual in ≥ 80% of months |
| Human approval | Information only; forecast snapshots preserved for comparison |
| Privacy | Commercial data only |
| Operating cost | Negligible |
| Expected impact | Better hiring and cash planning; ties into capacity-aware selling (F16) |

### F8 — Scope-creep detection (R3)

| Criterion | Definition |
| --- | --- |
| Business problem | Unbilled extra work is a direct margin leak (Gate 2 D2) |
| Required data | Agreement scope lines and allowance; client requests, comments and tasks created for the client |
| Model / integration | **Rule:** allowance consumption thresholds. **LLM classification** (batch, nightly): "Is this request within contracted scope?", answering in-scope / out-of-scope / unclear with the matched scope line |
| Input → output | New request or task → classification, plus a **draft change order** proposal when out of scope |
| Accuracy expectation | Out-of-scope precision ≥ 80% (avoid crying wolf); recall ≥ 60% on the evaluation set built from pilot change orders |
| Human approval | The account manager decides; the change order follows the normal internal and client approval |
| Privacy | Client communications content. Opt-in tenants only; minimized to request text and scope lines |
| Operating cost | ≈ $3 per month (batch) |
| Expected impact | More overage billed (the J8 metric: overage billed vs delivered ≥ 95%) |

### F9 — Profitability insights (R1 via assistant)

| Criterion | Definition |
| --- | --- |
| Business problem | Owners see margin numbers but not the causes |
| Required data | Client and project financial read models: time cost by role, fees recognized, overage, write-offs |
| Model / integration | **Deterministic decomposition** of margin change into rate, mix, overage and efficiency components. The LLM narrates it through F1 on request |
| Input → output | Client and period → driver breakdown and plain-language explanation |
| Accuracy expectation | Decomposition reconciles to the margin change exactly (arithmetic check). Narration passes the numeric-consistency check |
| Human approval | Information only |
| Privacy | `COST` class required; role cost rates only (never individual pay) |
| Operating cost | Included in F1 |
| Expected impact | Supports the north-star weekly margin review (J11) |

### F10 — Client communication assistance (R2, limited)

| Criterion | Definition |
| --- | --- |
| Business problem | Account managers write many routine updates in two languages |
| Required data | The thread or comment context, status of the related records, tenant tone guidelines |
| Model / integration | Claude Opus 5.5 drafts replies and status updates in Arabic and English, **inside Northstar comments and portal messages only** |
| Input → output | Context → a draft message the user edits |
| Accuracy expectation | ≥ 4/5 rating; 0 commitments the record doesn't support (checked: dates and amounts must match records) |
| Human approval | **A human always sends.** No auto-send |
| Privacy | Client-visible content only; internal comments are never inserted into client drafts (visibility check) |
| Operating cost | ≈ $9 per month |
| Expected impact | Faster responses; consistent bilingual tone |
| Limit | No generic "write anything" tool; it must stay tied to a record. Avoids feature creep for its own sake |

### F11 — Automated task creation (R2)

| Criterion | Definition |
| --- | --- |
| Business problem | Turning briefs and client requests into tasks is manual and inconsistent |
| Required data | Brief text and attachments, project template, service effort templates, team skills |
| Model / integration | Templates provide the structure; Claude Opus 5.5 fills the specifics (deliverables, subtasks, estimates as ranges, required skills) |
| Input → output | Brief → a proposed task breakdown (proposal card), then confirm to create |
| Accuracy expectation | ≥ 80% of proposed tasks accepted without major edits (pilot measurement); estimates use calibrated ranges |
| Human approval | Proposal → PM confirms |
| Privacy | Brief content; same tenant only |
| Operating cost | ≈ $4 per month |
| Expected impact | Faster kickoff (J3 ≤ 20 min) |

### F12 — Financial anomaly detection (R2)

| Criterion | Definition |
| --- | --- |
| Business problem | Duplicate vendor bills, unusual discounts, expenses outside policy, invoices out of pattern, missed billing |
| Required data | Invoices, vendor bills, expenses, payments, agreements, historical distributions |
| Model / integration | **Rules:** duplicates (vendor + amount + date window + reference similarity), policy limits, missing billing for an active retainer period, discount above norms. **Statistics:** robust z-score per category and vendor. No LLM |
| Input → output | Nightly checks → findings queue for Finance, each with evidence |
| Accuracy expectation | Duplicate detection precision ≥ 95%; overall findings precision ≥ 60% (tuned to keep the queue small); the "missed billing" rule has recall ≥ 95% |
| Human approval | Finance reviews; no automatic blocking except exact duplicates (which are blocked from approval until reviewed) |
| Privacy | Finance data; expenses linked to people are visible only to Finance and approvers |
| Operating cost | Negligible |
| Expected impact | Prevented duplicate payments; recovered unbilled work |

### F13 — Smart approval workflows (R1, no AI)

| Criterion | Definition |
| --- | --- |
| Business problem | Approvals get stuck, go to the wrong person, or get approved by the requester |
| Model / integration | The **approvals engine** (BACKEND §9): thresholds, delegation during leave (from the leave calendar), SLA reminders and escalation, central SOD checks. Deterministic and auditable, so **no AI** |
| Accuracy | 100% rule-conformant routing (tests) |
| Expected impact | J6 SLA ≤ 2 business days |

### F14 — Intelligent reminders (R1 rules, R3 timing)

| Criterion | Definition |
| --- | --- |
| Business problem | Missing timesheets, overdue approvals and invoices; reminder fatigue |
| Model / integration | **R1:** rules with deduplication (legacy notification keys), digests, quiet hours, escalation ladders. **R3:** learn the send time per user with the highest completion rate (simple bandit over 3–4 slots). No LLM |
| Accuracy | Timesheet compliance ≥ 90% by the first workday at pilots; reminder volume per user capped |
| Privacy | Behavioural timing data is kept per tenant and only aggregated |

### F15 — Document intake (R2)

| Criterion | Definition |
| --- | --- |
| Business problem | Receipts, vendor bills and briefs are typed in by hand |
| Required data | The uploaded file (PDF or image), vendor and client master data, tax codes |
| Model / integration | Claude Opus 5.5 vision with **structured outputs** (a schema per document type). **Rule validation:** arithmetic, tax rates, duplicate fingerprints, vendor matching. The legacy parsers are reused as validators |
| Input → output | File → extracted fields with per-field confidence, then a review screen, then a **draft** (expense, vendor bill) |
| Accuracy expectation | Totals, dates and tax amounts ≥ 98% exact on the evaluation set; any field below its confidence threshold is forced to review; 0 records created without human approval |
| Human approval | Always reviewed; drafts only (legacy rule) |
| Privacy | Receipts may contain personal data. Opt-in, minimized retention of the extracted text, and the original stored in the tenant's cell |
| Operating cost | ≈ $8 per month (batch); a cheaper model is an **option** (§3) |
| Expected impact | Expense and bill processing time ↓; fewer data-entry errors |

### F16 — Predictive resource planning (R3, non-LLM)

| Criterion | Definition |
| --- | --- |
| Business problem | Sales sells work without knowing whether the team can deliver it; estimates are systematically off (Gate 2 D1, D3) |
| Model / integration | **Estimate calibration:** ratio of actual to estimated hours per service, role and complexity, with shrinkage. **Capacity check:** tentative demand × calibration vs forecast capacity (F5) |
| Accuracy | Calibrated estimates reduce mean absolute percentage error vs raw estimates by ≥ 20% in backtest before shipping |
| Human approval | Information only; sales can proceed, with the warning logged |
| Expected impact | Fewer overload crunches; more realistic proposals (pillar 2) |

## 3. AI operating cost and pricing implications

These figures come from `cost_model.py`. The volumes are assumptions until measured in pilots.

| Scenario | Monthly cost (reference tenant) | Per seat (45) |
| --- | --- | --- |
| **A. All LLM features on Claude Opus 5.5** (default) | **$212.99** | **$4.73** |
| A at heavy usage (3× volumes) | $638.97 | $14.20 |
| B. Option: Sonnet 5.5 for drafts and explanations; Haiku 5.5 for extraction and classification | $194.41 | $4.32 |

**Findings:**

1. **The assistant (F1) is 83% of AI cost.** The levers that matter are on F1:
   - prompt caching of the system prompt and tool definitions (Opus 5.5 cache reads cost 0.05× of input);
   - per-route **effort** tuning (`low` for simple lookups);
   - tool-result size caps;
   - **per-seat fair-use allowances.**

   Swapping models on minor features saves only about 9% (scenario B).
2. **Scenario B is an option, not a decision.** Moving any route off Claude Opus 5.5 requires an evaluation showing equal quality on that route, plus your explicit approval. The default stays Opus 5.5.
3. **Pricing:** with a per-user price hypothesis of roughly $15–35 (Gate 2), typical AI cost (about $4.7 per seat) is affordable to include. Heavy use (about $14 per seat) is not.

   **Recommendation:**
   - Include a fair-use allowance, for example 40 assistant conversations per seat per month, pooled across the tenant.
   - Show usage to Owners.
   - Offer an AI add-on above the allowance.
   - Enforce hard caps (FR-AI-03).
4. **Batch** applies to F3, F4, F8 and F15 (month-end and nightly work), at 50% off.
5. **Pricing basis:** prices are first-party Claude API list prices. **Bedrock is priced separately by AWS**, and regional endpoints carry a premium. US-only inference (`inference_geo: "us"`) costs 1.1×. Cell- and region-specific pricing is confirmed when the provider route is chosen (governance §6).

## 4. Rollout sequence

| Release | AI and automation |
| --- | --- |
| R1 | F1 assistant (read tools and proposals); F4 risk rules; F5 capacity arithmetic; F9 via F1; F13 approvals engine; F14 reminder rules |
| R2 | F2 proposals; F3 client reports; F10 communication drafts; F11 task creation; F12 anomalies; F15 document intake; MCP server |
| R3 | F4 statistical; F5 and F16 calibration; F6 allocation; F7 sales forecast; F8 scope creep; F14 send-time learning |

Each feature ships only after its evaluation passes (governance §3) **and** it is enabled per tenant.
