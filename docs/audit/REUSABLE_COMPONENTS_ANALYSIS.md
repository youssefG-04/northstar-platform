# Reusable components analysis

The question here is what to carry into a rebuilt, multi-tenant product, and in what form. Everything below is a **Recommendation** to confirm at Gates 4 and 5.

Licensing: the repository contains no `LICENSE` file, and the code is the company's own. Third-party runtime libraries:

| Library | Licence |
| --- | --- |
| pypdf | BSD |
| reportlab | BSD |
| arabic-reshaper | MIT |
| python-bidi | LGPL (verified in the vendored metadata) |
| Pillow (vendored) | MIT-CMU (verified) |

**Assumption:** LGPL is acceptable for python-bidi when it is used as an unmodified, dynamically imported library. Legal review is needed before distributing a commercial product.

Dispositions:

- **Keep as specification:** the knowledge is reused through rule catalogues and acceptance tests; the code is rewritten.
- **Port:** adapt the code into the new architecture with modest changes.
- **Keep as asset:** data or content, reused largely as is.
- **Discard:** do not carry forward.

## 1. Domain logic: high value, keep as specification

| Component | Where | Why valuable | Why not reuse the code directly | Disposition |
| --- | --- | --- | --- | --- |
| Commercial invariants (L-1…L-16) | business.py (legacy repo HR-PLatform `backend/business.py`) `validate_values`, conversions, quotation actions | Hard-won rules: frozen financial terms, receipt allocation, no invented revenue allocation | Coupled to `sqlite3` rows, role strings and whole-table scoping | Keep as specification |
| Delivery rules (D-1…D-10) | `validate_task`, `review_deliverable`, `people_policy` | Team-first assignment, independent review, dependency integrity | Same | Keep as specification |
| Leave approval chain and balance logic (A-7, A-8) | service.py (legacy repo HR-PLatform `backend/service.py`) | Sequential stages, atomic balance deduction, self-approval ban | Year-bound, single calendar | Keep as specification, generalized (accruals, carryover, cross-year) |
| Payroll calculator (P-1…P-7) | `simulate_payroll`, `payroll_action` | Pending-decision guard, recalculate-then-freeze snapshot | Fixed policies; no statutory engine | Keep as specification; country rules become plug-ins |
| Evaluation governance (E-1…E-8) | evaluations.py (legacy repo HR-PLatform `backend/evaluations.py`), `people_policy.assigned_leader` | Directly answers the governance requirements; versioned reevaluation | Small and clean, but tied to the legacy scope helpers | Port (closest to reusable) |
| Confidential cases and surveys | workflows.py (legacy repo HR-PLatform `backend/workflows.py`) `cases`, `survey` | Strong privacy design (token bookmarks, suppression, no identity) | Fine as logic | Port |
| AI proposal / confirmation pattern | ai_tools.py (legacy repo HR-PLatform `backend/ai_tools.py`) `propose`, `decide_action` | Safe way to let AI act: dry run, same-user confirmation, expiry, execution through services | Depends on SQLite savepoints and legacy services | Keep the pattern; re-implement |
| Automation engine semantics | automation.py (legacy repo HR-PLatform `backend/automation.py`) | Idempotency keys, dedupe, retries, loop guard | In-process thread | Re-implement on a job queue |
| Document intake pipeline | documents.py (legacy repo HR-PLatform `backend/documents.py`) | Extraction plus validation plus human review plus draft-only apply | Rule-based extractors; 62 KB monolith | Keep the pipeline design; port the parsers selectively (`parse_amount`, `parse_date`, CSV bank mapping) |

## 2. Assets and content: keep as tenant seed packs

| Asset | Where | Disposition |
| --- | --- | --- |
| 14 profession-specific KPI sets and monthly report question sets (designer, media buyer, reel maker…) | platform_setup.py (legacy repo HR-PLatform `backend/platform_setup.py`) | Keep as an optional "Creative agency" template pack, not hard-coded |
| Department delivery workflows with required fields (content calendar, design brief…) | same | Keep as a template pack |
| Service catalog and project templates (milestones per service) | migration 005, `platform_setup` | Keep as a template pack |
| Default pipeline stages, lead statuses and sources | migrations 005 and 009 | Keep as defaults |
| Arabic UI dictionary (≈900 entries) | translations.js (legacy repo HR-PLatform `frontend/translations.js`) | Keep; convert to i18n resource files |
| Document categories and classification keywords (EN/AR) | documents.py (legacy repo HR-PLatform `backend/documents.py`) | Keep as data |
| Fictional 50-employee demo company generator | demo_company.py (legacy repo HR-PLatform `backend/demo_company.py`) | Keep as the basis for sandbox or demo tenants and load-test data |

## 3. Technical components

| Component | Where | Assessment | Disposition |
| --- | --- | --- | --- |
| Arabic-capable PDF rendering (reportlab, reshaping, bidi, font embedding) | report_pdf.py (legacy repo HR-PLatform `backend/report_pdf.py`), report_schema.py (legacy repo HR-PLatform `backend/report_schema.py`) | Works; tested; non-trivial to get right | Port (if a Python backend is chosen) |
| Structured report JSON schema and validator | `report_schema.py`, report-format.js (legacy repo HR-PLatform `frontend/report-format.js`) | Useful contract between AI output and renderer | Port |
| AI provider adapter (OpenAI Responses / Gemini, retries, strict schema) | ai_providers.py (legacy repo HR-PLatform `backend/ai_providers.py`), ai.py (legacy repo HR-PLatform `backend/ai.py`) | Small; replace with an official SDK and a provider abstraction | Port the ideas |
| Password hashing / session hashing | db.py (legacy repo HR-PLatform `backend/db.py`), server.py (legacy repo HR-PLatform `backend/server.py`) | Sound primitives | Replace with a vetted identity solution; keep the parameters as a minimum |
| CSV formula-injection neutralization | `export_csv` | Correct practice | Keep as a requirement |
| Upload signature checks | `workflows.upload`, `platform_api.attachment` | Good baseline | Keep as a requirement; add scanning |
| Audit before/after with secret scrubbing | `business.audit` | Good baseline | Keep as a requirement; add tamper evidence |
| Backup-before-migration | db.py (legacy repo HR-PLatform `backend/db.py`) | Good discipline | Keep the principle (PostgreSQL PITR and pre-migration snapshots) |
| Telemetry error counter | telemetry.py (legacy repo HR-PLatform `backend/telemetry.py`) | Minimal | Replace with real observability |

## 4. Discard

| Component | Reason |
| --- | --- |
| HTTP server, if-chain routers, bootstrap mega-payload | Not production-grade; no contract |
| `scope_ids` / `records` whole-table scoping | Does not scale; cannot express tenancy |
| Hard-coded role checks | Replaced by a permission model |
| Startup data mutation (`configure`) | Unsafe in multi-tenant systems |
| Frontend shell and CSS layers | Rebuild on a design system |
| Leftover runtime files in `data/` (e2e databases, e2e backups) | Not source; clean up |

## 5. Tests as the bridge

The 164 Python tests and 29 Playwright specs are the most portable asset. Many assert *business outcomes* ("a receipt cannot exceed the invoice balance", "a leader cannot evaluate their manager") rather than implementation details.

**Recommendation:** before reconstruction starts, extract them into a technology-neutral rule catalogue: rule ID, given / when / then, and source test. Then re-implement them against the new API as the first quality gate.

[LEGACY_BUSINESS_WORKFLOWS.md](LEGACY_BUSINESS_WORKFLOWS.md) provides the IDs to start from.
