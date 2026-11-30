# ADR-0015: AI integration

- **Status:** Accepted (Gate 4 proposal)

## Context

The requirements are FR-AI-01 to FR-AI-04 and NFR-AI-01, plus SOD-6. Every AI action is a proposal that a human confirms.

The legacy has a working, permission-scoped tool loop with proposals and confirmation, and adapters for OpenAI-compatible APIs and Gemini. Bedrock Claude models in the UAE run through cross-region inference, so data may be processed outside the region (TECHNOLOGY_STACK_EVALUATION §5.1).

## Decision

1. **Provider abstraction:** one internal interface for chat with tools, structured output and embeddings. Adapters:
   - **Anthropic Claude**, the default, on the current model family, via Amazon Bedrock or the Anthropic API;
   - OpenAI;
   - Gemini, kept from the legacy.

   The model is chosen **per task by evaluation** (NFR-AI-01): quality, latency and cost on our datasets. Model IDs are configuration, not code.
2. **Tools = application-service queries and commands**, executed through the policy layer (ADR-0014) as the requesting user.
   - Write tools create **proposals only**: a dry run, then confirmation by the same user, then execution, then audit. This generalizes the legacy design.
   - The forbidden-actions list is enforced by the policy layer, not by prompts.
3. **Data handling:**
   - AI features are **off by default per tenant**. An Owner enables them after seeing a disclosure of the provider, the processing location (including cross-region inference) and retention.
   - Minimization: only the fields a tool returns go to the model. `COMP` and `HLTH` classes are never sent unless a specific feature requires them and the user holds the class.
   - The contract requires no training on customer data.
4. **Safety:**
   - Content from documents, emails and client inputs is marked untrusted; injection heuristics are carried over from the legacy.
   - Output is validated against schemas.
   - Every number in a report must trace to a tool result.
5. **Cost:** usage metering per tenant and feature; fair-use allowance and hard caps (FR-AI-03); caching of repeated tool reads.
6. **Customers' own AI (R2):** an MCP server exposes the same scoped tools with API-token auth (FR-AI-04).

## Consequences

- No lock-in to one model vendor.
- The legal basis for cross-border AI processing must be covered in the Egypt and Saudi transfer assessments.
- Before each AI feature ships, an evaluation dataset must exist for it.
