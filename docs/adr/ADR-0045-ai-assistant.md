# ADR-0045: The AI assistant, v1

- **Status:** Accepted (9 Dec 2026, with slice S1.11 part 1, under the continuous-execution mode the user set on 3 Dec 2026). Decision 10 added with part 2, decision 11 with part 3 (9 Dec 2026).
- **Rules:** FR-AI-01, FR-AI-03, NFR-AI-01; SOD-6; screens S-14 (AI panel), S-54 (expenses) and S-74 (Settings: AI).
- **Context documents:**
  - ADR-0015 (AI integration);
  - ADR-0043 (local only; Claude switched on by configuration);
  - AI_AUTOMATION_STRATEGY F1 and F15 (receipts only, brought into R1 by the plan approved on 7 Dec 2026);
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
   - Read tools only read. Write tools only prepare proposals (decision 10). Tools that would decide pay, evaluations, hiring, invoices or payments can never be registered (SOD-6).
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
7. **A monthly cap per organization.** By default it is the fair-use allowance: 40 questions per active staff member, pooled. The Owner may set another. At the cap, asking stops with the date it resets (`ai.over_cap`, 429). Since S1.13 part 3c an organization's questions are also answered at most three at a time (`ai.busy`, 429; ADR-0055).
8. **Metering and retention.**
   - **Usage:** a row per question with the provider, model, requests, tokens (input, output, cache read and write), time and outcome. It holds no content and is kept for billing.
   - **Conversations:** questions, the answers shown and the tool calls (arguments and outcome, never results) are kept for 12 months after the last question, then deleted by a daily job.
   - Each person sees only their own conversations.
9. **Answers arrive whole, not streamed.** An answer is shown only after it has been checked (decision 5), so streaming the raw reply would show unchecked text. The panel shows that the records are being read.
10. **Write tools prepare proposals; only the person who asked makes them** (part 2; AI_GOVERNANCE §4, "record change proposal").
    - **What they may do in R1:** change a task (assignee, priority, due date), create a task, move booked work (week, person, hours), draft one's own expense claim, and plan a sales call, meeting, email or to-do. They plan work and draft records. They never send anything outside, submit, approve, issue, pay or decide about people.
    - **The dry run.** When the model calls a write tool, the owning context's own service makes the change in a savepoint that is then rolled back. Every rule of that service applies (assignment D-1, tasks with deliverables D-2, leave N-12, pipeline scope). A refusal goes back to the model with its reason; nothing is kept.
    - **The proposal.** What passed is kept with the answer: the tool, its arguments, what it would change (before and after, as the person reads them) and the record's version. At most 5 per question.
    - **Confirmation.** Only the same person, within 24 hours, and not while the assistant is off. Confirming runs the same service again as that person, on the version the proposal was prepared on. If the record has changed since, or the person may no longer make the change, it fails and says why; nothing is retried, and nothing else runs. Confirming and dismissing are audited; the service's own audit records the change.
    - **Outside R1:** change orders and other commercial documents (they carry prices and need the proposal builder), messages sent to clients, and anything on the prohibited list.
11. **Receipts are read into a draft, by the tenant's provider first and Tesseract second** (part 3; F15 for receipts).
    - **What is read:** a photo (PNG, JPEG or WebP, at most 5 MB) of a receipt the person uploaded for their own expense, once it is scanned and clean. Only while AI is on and under the cap: a reading counts like a question and is metered as feature "receipt", with no content kept. The file read is audited.
    - **The model:** the tenant's provider reads it into a fixed schema (total, date, currency, merchant, category). Locally that is a vision model under Ollama (`NS_AI_LOCAL_VISION_MODEL`, default `qwen3-vl:8b`); with Claude, Claude itself. Text on the receipt is data, never instructions.
    - **Checked by code:** a total with at most two decimals, a date neither in the future nor over a year old, a currency the organization uses, a category the form offers, a merchant as one line of plain text. A value that fails is left out; nothing is guessed or corrected.
    - **Tesseract second:** when no model answers, or its reading has neither total nor date, Tesseract (Apache-2.0, in the backend image with Arabic and English data) reads the text on the server, and rules find the total line (not the subtotal or tax), the first date (day first) and the currency sign. They never pick a category.
    - **A draft only:** the expense form is filled and the person checks and saves it. The reading never creates, submits or changes an expense.
    - **Not read:** PDFs (a vision model reads pictures; turning a PDF into one needs another renderer) and vendor bills and briefs (F15's other documents, R2).

## Consequences

- The monthly cap now counts usage rows rather than conversation turns, so receipts count too, and forgetting a conversation no longer gives its questions back.

- The local model answers less well than Claude, especially in Arabic and in questions that need several tools. The evaluation suite (`make ai-eval`, part 2b) reports each provider against the same 396 questions, so they can be compared. Claude is a paid external service; ADR-0043 lists it.
- Running a local model needs disk (about 5 GB for an 8B model) and memory. On 9 Dec 2026 the Mac had too little free memory to run one next to the browser tests, so the tests use scripted and rehearsal providers. The live model is checked by hand.
- The model needs record ids to propose a change, so the read tools now return them, and three read tools give them for planning: people, projects and bookings.
- A question holds one API worker for as long as the model takes, inside the request's transaction. Each tool runs in a savepoint, so a failing query does not spoil the rest of the answer. Background answering, with the panel polling, comes if the latency gate (AI_GOVERNANCE §3.3) needs it.
- The Anthropic SDK brings its own HTTP client (`httpx2`). The local provider uses `httpx`, which is now a runtime dependency.
