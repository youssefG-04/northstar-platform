# ADR-0045: The AI assistant, v1

- **Status:** Accepted (9 Dec 2026, with slice S1.11 part 1, under the continuous-execution mode the user set on 3 Dec 2026).
- **Rules:** FR-AI-01, FR-AI-03, NFR-AI-01; SOD-6; screens S-14 (AI panel) and S-74 (Settings: AI).
- **Context documents:**
  - ADR-0015 (AI integration);
  - ADR-0043 (local only; Claude switched on by configuration);
  - AI_AUTOMATION_STRATEGY F1;
  - AI_GOVERNANCE_AND_EVALUATION §2 to §6;
  - BACKEND_ARCHITECTURE §10.

## Decision

1. **One provider interface, three implementations.** The assistant talks to a `Provider` (`contexts/ai/domain/messages.py`):
   - **Local:** an open-weights model served by Ollama on the same machine. This is the default (`NS_AI_LOCAL_MODEL`, `qwen3:8b` unless configured). It is free, and nothing leaves the machine.
   - **Claude:** through the official Anthropic SDK, offered only when `NS_AI_CLAUDE_KEY` is set. The model is `NS_AI_CLAUDE_MODEL`, by default Claude Opus 5.5. It follows the governance rules:
     - adaptive thinking;
     - effort set per route;
     - strict tool schemas with automatic tool choice;
     - the answer as structured output;
     - the system prompt and tools cached;
     - server-side fallback on refusals.
   - **Rehearsal:** no model. It is used by the browser tests and by demos without a model.

   Model names are configuration only.
2. **Each tenant chooses where its AI runs, and it is off until the Owner turns it on.**
   - Turning it on, or moving it to another provider, needs the **Owner**, and the disclosure for that provider accepted. The disclosure says where questions and records are processed, and that pay and health records are never read.
   - The change is audited.
   - `NS_AI_OFF=1` turns the assistant off everywhere (the global kill switch).
3. **The assistant reads only through tools, as the person asking.**
   - Each tool calls one query of another context's application layer, with the person's own actor. It needs the same permission as the page that shows those records. A tool the person may not use is not offered to the model, and is refused if called.
   - Arguments are checked against the tool's schema; unknown arguments are refused.
   - Results are kept small, and written in the units people read (money in currency units, time in hours, shares in percent). A figure that is restricted, or unavailable, says so, with its reasons.
   - The tools live in the AI context (`contexts/ai/application/tools.py`), not in an `ai_tools.py` per context as BACKEND_ARCHITECTURE §10 sketched. One registry is simpler to review. The import contracts still forbid the AI context from reaching other contexts' models.
   - The tools only read. Tools that would decide pay, evaluations, hiring, invoices or payments can never be registered (SOD-6).
   - Proposals for changes (write tools) come in part 2.
4. **The loop is bounded:** at most 4 rounds of tool calls and 12 calls per question. Each result is numbered as a source (S1, S2, ...).
5. **What an answer may show is decided by code, not by the model.** The answer separates facts, calculations, predictions and recommendations, each citing its sources.
   - Every number in a statement must appear in the sources it cites, or in the question, allowing for rounding. Western and Arabic-Indic digits are both read. A statement that fails is left out, and the panel says how many were left out.
   - A fact must cite a source.
   - A calculation names an operation (sum, difference, ratio, percent change, share) and operands taken from sources. The result is computed by code.
   - A reply that is not a valid answer is not shown.
   - Nothing is made up. When the model cannot be reached the answer is "unavailable", and such questions do not count towards the cap.
6. **Untrusted text is data.**
   - Tool results are bounded in length, items and depth.
   - Keys that must never leave are dropped: secrets, pay, national ids, IBANs, leave reasons, medical details.
   - Text that reads like an instruction is flagged, in English or Arabic, and the model is told it is data. The flag is logged.
   - Permissions never depend on the model's obedience.
7. **A monthly cap per organization.** By default it is the fair-use allowance: 40 questions per active staff member, pooled. The Owner may set another. At the cap, asking stops with the date it resets (`ai.over_cap`, 429).
8. **Metering and retention.**
   - **Usage:** a row per question with the provider, model, requests, tokens (input, output, cache read and write), time and outcome. It holds no content and is kept for billing.
   - **Conversations:** questions, the answers shown and the tool calls (arguments and outcome, never results) are kept for 12 months after the last question, then deleted by a daily job.
   - Each person sees only their own conversations.
9. **Answers arrive whole, not streamed.** An answer is shown only after it has been checked (decision 5), so streaming the raw reply would show unchecked text. The panel shows that the records are being read.

## Consequences

- The local model answers less well than Claude, especially in Arabic and in questions that need several tools. The evaluation suite reports both side by side; it comes with part 2. Claude is a paid external service; ADR-0043 lists it.
- Running a local model needs disk (about 5 GB for an 8B model) and memory. On 9 Dec 2026 the Mac had too little free memory to run one next to the browser tests, so the tests use scripted and rehearsal providers. The live model is checked by hand.
- A question holds one API worker for as long as the model takes, inside the request's transaction. Each tool runs in a savepoint, so a failing query does not spoil the rest of the answer. Background answering, with the panel polling, comes if the latency gate (AI_GOVERNANCE §3.3) needs it.
- The Anthropic SDK brings its own HTTP client (`httpx2`). The local provider uses `httpx`, which is now a runtime dependency.
