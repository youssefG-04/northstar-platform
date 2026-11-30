# Gate 4 spike results

Date: 29 November 2026. These are the three engineering spikes approved at Gate 4 (FINAL_TECHNOLOGY_DECISIONS §4, items 4–6).

The spike code is throwaway and is archived for reproducibility in [spikes/](spikes/). It is not product code.

**Environment:**

- Tenancy and policy spikes: PostgreSQL 17.12 (local, throwaway cluster on TCP 55432); Python 3.13.5; Django 5.2.19; django-ninja 1.8.0; psycopg 3.3.9.
- PDF spike: WeasyPrint 70.0 in a `python:3.13-slim` Docker container, with Pango, HarfBuzz and Noto fonts.

## Spike 1 — Tenant isolation with PostgreSQL row-level security, Django and pooled connections

**Setup:**

- Two database roles:
  - `app_owner`: owns the tables and runs migrations.
  - `app_user`: the application role, **not** the owner and `NOBYPASSRLS`.
- Row-level security is enabled and forced on all tenant tables.
- The policy is `organization_id = NULLIF(current_setting('app.org_id', true), '')::bigint`, with both `USING` and `WITH CHECK`.
- The tenant context is set by `set_config('app.org_id', …, true)`, which is transaction-local, inside `transaction.atomic()`.
- A persistent Django connection (`CONN_MAX_AGE=600`) stands in for pooled-connection reuse.
- Two tenants with 5,000 tasks each.

| # | Check | Result |
| --- | --- | --- |
| S1.1 | No tenant context → the application role sees 0 rows (fails closed) | PASS |
| S1.2 | Insert without tenant context is rejected | PASS |
| S1.3 / S1.4 | Tenant A sees only its 5,000 rows; B rows visible in A = 0; and vice versa | PASS |
| S1.5 | After commit, the reused connection carries no tenant context (0 rows visible) | PASS |
| S1.6 | **Finding:** after a transaction-local set ends, the setting reads `''` (empty string), not NULL | Confirmed |
| S1.7 | `WITH CHECK` blocks writing a row that belongs to another tenant | PASS |
| S1.8 | **Composite FK** `(organization_id, project_id)` blocks referencing another tenant's project | PASS |
| S1.9 | **Risk shown:** with a single-column FK, a cross-tenant reference **succeeds** despite row-level security (FK checks bypass it) | Demonstrated |
| S1.10 | Transaction-pooling simulation: a session-level `SET` **leaked all 5,000 rows** to the next transaction on the same connection; `SET LOCAL` / `set_config(…, true)` leaked 0 | PASS |
| S1.11 | The planner uses the `(organization_id, id DESC)` index, with the row-security predicate as the index condition. Execution time was 0.024 ms for a 51-row page | PASS (2nd run) |

About S1.11: the first full run **failed**. Immediately after the bulk insert, the planner had stale statistics, estimated 8 rows, and chose a sort. After `ANALYZE`, the index plan was used. The spike now runs `ANALYZE` after seeding, which mirrors what production imports must do. The second full run passed 18/18.

## Spike 2 — Policy `scope_filter` with Django Ninja cursor pagination and an N+1 budget

**Setup:**

- `scope_filter(member, 'task.view', Task)` returns a database filter: owner = all, manager = own team, member = own assignments.
- The list endpoint uses `select_related` and keyset (cursor) pagination.
- The Ninja OpenAPI contract is generated.

| # | Check | Result |
| --- | --- | --- |
| S2.1 | Owner walks all 5,000 tasks over 25 cursor pages with no duplicates or gaps | PASS |
| S2.2 / S2.3 | Manager sees only team tasks (3,334); member only own tasks (1,667). Filtering happens in SQL | PASS |
| S2.4 | A member of tenant A presenting tenant B → 403 (membership invisible under B's row security) | PASS |
| S2.5 | Queries per request are **constant at 5** for page sizes 10, 50 and 200 (no N+1) | PASS |
| S2.6 | Manager first page (50 rows): median 1.9 ms, p95 2.0 ms on local PostgreSQL | PASS (local only; not a production figure) |
| S2.7 | OpenAPI contract generated, with a typed `TaskPage` schema | PASS |

## Spike 3 — Bilingual Arabic/English invoice PDF with WeasyPrint

**Setup:** an RTL Arabic tax invoice with:

- mixed-direction lines ("إدارة حسابات Instagram و TikTok", "Media buying fee — Meta Ads (10% of spend)");
- Arabic-Indic digits, and grouping and decimal separators (٤٥٬٠٠٠٫٠٠);
- 14% VAT computed with `Decimal` (subtotal 78,700.00 + VAT 11,018.00 = 89,718.00 EGP);
- Latin codes (invoice number, tax ID) isolated with `<bdi>`;
- an English total in parentheses.

| Check | Result |
| --- | --- |
| Arabic shaping (joined letters), RTL table layout, mixed-direction lines in the correct order | PASS (visual inspection of the rendered page: [spikes/pdf/invoice-page-1.png](spikes/pdf/invoice-page-1.png)) |
| Fonts embedded, as subsets with Unicode maps, so text is searchable and copyable (`pdffonts`: Noto Naskh Arabic, Noto Sans) | PASS |
| Arithmetic and rounding (`Decimal`, half-up) | PASS |
| Page footer digits | First render showed Western digits ("صفحة 1 من 1"). Fixed with `counter(page, arabic-indic)`; text extraction then shows "صفحة ١ من ١". The archived image is from the first render |

## Design rules adopted from the spikes

These rules are now binding in [MULTI_TENANCY_DESIGN.md](MULTI_TENANCY_DESIGN.md) and [DATABASE_ARCHITECTURE.md](DATABASE_ARCHITECTURE.md).

| Rule | Evidence |
| --- | --- |
| **R-1** Row-security policies must use `NULLIF(current_setting('app.org_id', true), '')`. Without it, a reset connection raises a cast error instead of failing closed cleanly | S1.6 |
| **R-2** Set the tenant context **only** with `set_config(…, true)` / `SET LOCAL` inside a transaction. Session-level `SET` is forbidden, and a lint check enforces it | S1.10 (5,000-row leak) |
| **R-3** **Every** reference between tenant tables uses a composite FK `(organization_id, <ref>_id)` → `(organization_id, id)`. Single-column FKs between tenant tables are forbidden, and an architecture test enforces it | S1.8, S1.9 |
| **R-4** Every tenant table has indexes leading with `organization_id`. Bulk loads and imports run `ANALYZE` on the affected tables | S1.11 |
| **R-5** List endpoints filter in SQL through the policy `scope_filter`, use keyset pagination, and have a fixed query budget tested in CI | S2.1–S2.5 |
| **R-6** PDFs: HTML templates with `dir="rtl"`; Latin codes wrapped in `<bdi>`; locale-aware digit formatting; `arabic-indic` counters; embedded Noto (or brand) fonts | Spike 3 |

## Limits of these spikes (not yet verified)

- **PgBouncer itself was not run.** Transaction pooling was simulated by reusing one connection across transactions. The semantics are the same because `SET LOCAL` is scoped to the transaction, but an integration test with the managed proxy or PgBouncer is required in R0.
- Latency was measured on local hardware only. Production performance is verified against NFR-PERF-01 in R0 and R1 load tests.
- Rendering was checked on one invoice layout. The R1 billing slice adds templates for long tables across pages, legal footers and e-invoice QR codes.
