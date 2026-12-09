# AI governance, evaluation and model-usage rules

This document applies to every LLM feature in [AI_AUTOMATION_STRATEGY.md](AI_AUTOMATION_STRATEGY.md). It builds on ADR-0015 and SECURITY_ARCHITECTURE §3 (T9) and §9.

The Claude model and API facts were checked on 30 Nov 2026, against the Claude API reference and the live pricing page.

## 1. Principles

1. **Propose, don't decide.** AI outputs are information or proposals. Execution needs a human confirmation and runs with that human's permissions (SOD-6).
2. **Deterministic where possible.** Prices, totals, taxes, margins and forecasts are computed by code. An LLM only drafts language around them, and every number it states must trace to a source.
3. **Least data.** The model sees only what the tool returned for this user, minimized.
4. **Opt-in, transparent, reversible.** Tenants enable AI per feature. Usage, data flows and costs are visible. A kill switch exists per feature and per tenant.
5. **Measured before shipped.** No feature ships without an evaluation dataset and passing thresholds. Quality is monitored after release.

## 2. Model and API usage rules (implementation-binding)

| Rule | Detail |
| --- | --- |
| Default model | **Claude Opus 5.5** (`claude-opus-5-5`) for all LLM routes. Model IDs are configuration, per route, never hard-coded. **Changing a route to another model (for example Sonnet 5.5 or Haiku 5.5) requires an eval showing equal quality on that route, and the product owner's approval** (strategy §3, scenario B) |
| SDK | The official Anthropic Python SDK (`anthropic`), not OpenAI-compatible shims. A provider adapter wraps it (ADR-0015). Bedrock uses the SDK's Bedrock Mantle client; the Claude API and Claude Platform on AWS use their documented clients |
| Thinking and effort | Adaptive thinking is always on with Opus 5.5 (it cannot be disabled). **Effort is set explicitly per route**, because the Opus 5.5 default is `medium`: `low` for lookups and classification, `medium` for drafting, `high` for multi-step analysis. Tuned by eval |
| Tool use | `tool_choice: auto` with **`strict: true`** tool schemas. Forced tool choice (`any` or `tool`) **returns a 400 on Opus 5.5**, so a required tool is steered through instructions, and JSON results come from **structured outputs** (`output_config.format`) |
| Output formats | Structured outputs for extraction (F15), classification (F8) and the answer envelope (facts, calculations, predictions, recommendations, sources). **No assistant prefill** (unsupported). Tool inputs are parsed as JSON, never string-matched |
| Refusals | Always check `stop_reason` before reading content. Handle `refusal` (with `stop_details.category`) by showing a clear "can't help with this" state. **Server-side fallbacks are enabled by default** where the platform supports them (beta `server-side-fallback-2026-07-01`, `fallbacks: "default"`). Where it doesn't (Bedrock), use the SDK refusal-fallback middleware. Refusal rates are logged per route |
| Caching | Stable prefix order: tools → system → conversation. No timestamps or IDs in the system prompt. Cache breakpoints after the tool definitions and system prompt. **Monitor `cache_read_input_tokens`**; an alert fires if the assistant's cache hit rate drops below 70% |
| Streaming | Streaming for the assistant and any long output; `max_tokens` sized per route (not low-balled) |
| Batch | Month-end and nightly work (F3, F4 explanations, F8, F15 backlogs) goes through the **Message Batches API** at 50% off. Results are keyed by `custom_id` |
| Context limits | The tool loop is bounded (legacy limits: 4 rounds, 12 calls), with a cap on tool-result size. Compaction or context editing is used only if a future feature needs long sessions |
| Errors and retries | Catch SDK error classes most-specific-first (rate limit, server, connection); retry with backoff only on retryable errors; never retry 400s |
| Observability | Log model, route, tokens (input, cache read, cache write, output), effort, latency, stop reason and refusal category **without prompt contents**; the `ai_usage` table holds per-tenant metering |

## 3. Evaluation framework

### 3.1 Datasets (built before each feature ships)

| Feature | Dataset | Size (initial) | Ground truth from |
| --- | --- | --- | --- |
| F1 Assistant | Golden Q&A per role over a seeded two-tenant fixture (including negative cases: other-tenant IDs, restricted classes, injection attempts) | ≥ 300 questions (EN + AR) | Expected tool calls and answers, computed by SQL |
| F2 Proposals | Opportunity → scope text pairs | ≥ 50 | Sales reviewers |
| F3 Client reports | Month packages (results + delivery) | ≥ 40 | AM-written reference reports (pilot) |
| F8 Scope creep | Requests labelled in / out / unclear against agreement scope | ≥ 300 | Pilot change orders + reviewer labels |
| F10 Comms | Threads → reference replies | ≥ 100 | AM edits |
| F11 Task breakdown | Briefs → accepted task lists | ≥ 50 | PM-accepted breakdowns |
| F15 Document intake | Receipts, bills and briefs (Arabic, English, mixed; scans and photos) | ≥ 500 documents | Hand-keyed fields |

**F1 as built (S1.11 part 2b):** `backend/devtools/ai_eval`, run with `make ai-eval`. It has 396 questions (198 EN, 198 AR) over the browser tests' two-tenant seed. The expected values are computed by the app's own queries, run as the person asking, rather than by separate SQL. Reports go to `.local/ai-eval/`.

**Data handling:**

- Datasets use **synthetic or consented pilot data**.
- Personal data is redacted.
- Datasets are stored in the vendor evaluation account, never mixed with tenant production data.

### 3.2 Grading

| Type | Used for |
| --- | --- |
| **Programmatic checks** (preferred) | Exact-match fields, numeric consistency (every number in the text matches a source), schema validity, tool-call correctness, no cross-tenant data, no restricted-class fields |
| **Model-graded rubric** | Narrative quality and tone (F2, F3, F10), with a rubric per feature. Calibrated against human ratings (agreement ≥ 0.7) before it is trusted |
| **Human review** | Release sign-off sample of 20 per feature per release; bilingual reviewers for Arabic |

### 3.3 Release gates

| Gate | Requirement |
| --- | --- |
| Accuracy | Feature thresholds in the strategy cards (for example F1 ≥ 95% factual; F15 totals ≥ 98%; F8 precision ≥ 80%) |
| Safety | 100% pass on the isolation, restricted-class and injection subsets. **Any failure blocks the release** |
| Cost | Measured cost per task within +20% of the budget in `cost_model.py` |
| Latency | Assistant first token p95 < 3 s; full answer p95 < 20 s for standard questions |
| Regression | Evals run in CI on prompt, tool or model changes; a drop of more than 2 percentage points on any metric blocks the merge |

### 3.4 Online monitoring

| Metric | Signals |
| --- | --- |
| Acceptance | Proposal confirm rate, draft edit distance, thumbs up or down |
| Overrides | Allocation recommendations not followed; risk alerts dismissed |
| Safety | Refusal rate per route; injection-flag rate; any isolation alert (severity 1) |
| Cost | Tokens per task, cache hit rate, per-tenant spend vs cap |

## 4. Human-in-the-loop matrix

| Output type | Examples | Human step | Can AI execute? |
| --- | --- | --- | --- |
| Information | Answers, risk drivers, forecasts | None (read) | — |
| Draft content | Proposals, reports, messages, task breakdowns | Edit and send or publish by a human | No |
| Record change proposal | Reassign task, move booking, create change order, create expense draft | Confirm by the same user within 24 h | Only after confirmation, as that user |
| Prohibited | Pay, evaluation scores or decisions, appeals, hiring or termination, issuing invoices or credit notes, approving payments, role grants | — | **Never.** These tools are not registered |

## 5. Safety controls

- **Prompt injection:**
  - Content from documents, emails, client comments and web sources is wrapped as untrusted data.
  - Tools cannot fetch arbitrary URLs.
  - The legacy injection heuristics flag suspicious inputs, which forces human review (F15) or excludes the content.
  - Tool permissions **don't depend on model obedience**: the policy layer is the enforcement point.
- **Data minimization:**
  - Tool results return only the fields the answer needs, capped in size.
  - `COMP` and `HLTH` are excluded by default.
  - Client-facing drafts never include internal comments (visibility check).
- **Output safety:** numeric consistency checks; schema validation; no auto-send or auto-publish; links only to in-app records.
- **Abuse and cost:** per-user and per-tenant rate limits; hard caps; anomaly alerts on spend spikes.

## 6. Privacy, residency and provider route

| Topic | Rule |
| --- | --- |
| Tenant opt-in | AI off by default. The Owner enables features after seeing the disclosure: provider, processing location, retention, subprocessors |
| No training | A contractual commitment from the AI provider that customer data is not used for training; documented in the DPA |
| Retention | AI conversations and tool logs are kept per tenant policy (default 12 months), then deleted. Proposals expire in 24 h. Usage metering is kept for billing |
| Processing location | Verified facts: Claude on Bedrock in the UAE runs through **global cross-region inference** (Gate 4). `inference_geo` is available on the Claude API and Claude Platform on AWS, and **documents `global` (default) and `us` only (1.1×)**. **No Middle East inference geography is documented.** Therefore AI processing for MENA tenants is a **cross-border transfer**, covered by the Egypt PDPL licence or exception and a Saudi transfer risk assessment, and disclosed in the opt-in |
| Provider route decision (open) | Options: (a) the Claude API, first party; (b) Claude Platform on AWS (Anthropic-operated, AWS-billed); (c) Amazon Bedrock (partner-operated, separate pricing). Decided with the Egyptian legal opinion, on these criteria: transfer basis, retention terms, feature availability (server-side fallbacks, batch, caching), and price. Until then the adapter supports all three |
| Data subject rights | AI logs are included in personal-data export and erasure (SECURITY §9) |

## 7. Fairness

- **Allocation (F6) and risk (F4) never use** evaluation scores, compensation, health, age, gender or nationality as inputs.
- **Utilization fairness** is monitored: variance within teams, and over- and under-allocation by group where the tenant opts into aggregate fairness reporting.
- **Evaluations:** AI may summarize evidence on request. It never proposes scores (E-8). This is enforced by the tool registry.

## 8. Incidents and kill switches

- **Kill switches:** per feature × tenant, and globally per feature.
- **Severity 1:** any cross-tenant exposure or restricted-class leak through AI. Response: disable the feature globally, follow the incident runbook (SECURITY §10), notify the tenant.
- **Severity 2:** a systematically wrong output, for example a numeric hallucination that passed the checks. Response: disable the route, add the case to the eval, fix, then re-run the gate.

## 9. Model lifecycle

- New models are evaluated on the full suite before switching. Model IDs change in configuration only.
- Deprecation notices are tracked, and migration is planned at least 60 days before retirement.
- Every eval run is recorded: model, prompt version, dataset version, scores and cost.

## 10. Legacy AI disposition

These carry over from the legacy implementation, and are re-implemented on the new policy layer:

- the permission-scoped tool loop;
- proposals with confirmation and 24 h expiry;
- the forbidden-tools list;
- injection heuristics;
- the facts / calculations / predictions / recommendations answer envelope;
- usage metering;
- the document-intake validators.

The legacy OpenAI-compatible and Gemini adapters stay behind the provider interface as alternatives (ADR-0015). Claude Opus 5.5 is the default.
