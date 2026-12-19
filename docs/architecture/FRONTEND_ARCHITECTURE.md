# Frontend architecture

- **Stack:** React, TypeScript, Vite single-page apps (ADR-0004); i18n and RTL (ADR-0020).
- **Scope:** visual design, components and screens are designed in Phase Six (design system, information architecture, screen specs). This document fixes the **technical structure** those designs plug into.

## 1. Applications and packages (frontend workspace, pnpm)

```
frontend/
├─ apps/
│  ├─ staff/          # agency staff application (all internal roles)
│  └─ portal/         # client portal (Client memberships only) — separate bundle & route tree
├─ packages/
│  ├─ api-client/     # GENERATED from OpenAPI (types + fetchers + TanStack Query hooks); never hand-edited
│  ├─ ui/             # design system: tokens, primitives (Radix-based), data grid, scheduler, charts, forms
│  ├─ i18n/           # ICU message catalogs (en, ar), formatters (money, dates, numbers, digits), RTL helpers
│  ├─ auth/           # session, CSRF, step-up flows, membership switcher
│  ├─ permissions/    # capability checks for UI affordances (server remains authoritative)
│  └─ testing/        # MSW handlers generated from OpenAPI, test utils, a11y + RTL helpers
└─ e2e/               # Playwright suites (en + ar), visual regression baselines (LTR + RTL)
```

**Why the portal is separate:**

- No internal-only code, routes or strings ship to clients (SOD-8).
- A smaller bundle.
- Its own content-security policy and branding.
- The portal uses only the narrower portal API (API_SPECIFICATION §8).

## 2. Feature modules (staff app)

Feature folders mirror the bounded contexts:

`home` · `crm` · `commercial` (catalogue, rate cards, proposals, agreements, change orders) · `delivery` · `resourcing` (scheduler, capacity) · `time` · `finance` · `results` · `people` · `approvals` (inbox) · `reports` · `ai` (assistant panel, proposals) · `settings` (organization, legal entities, policies, roles, integrations) · `admin` (subscription, export, break-glass approvals).

Each feature contains:

- `routes.tsx`: route definitions with loaders that prefetch queries;
- `pages/`;
- `components/`;
- `hooks/`, which wrap the generated API hooks;
- `forms/`, with Zod schemas derived from the OpenAPI types;
- `__tests__/`.

**Rules:**

- A feature may import from `packages/*` and its own folder only. Cross-feature navigation goes through typed route links, not imports (lint-enforced).
- No direct `fetch`. All server I/O goes through `api-client`.

## 3. State management

| State kind | Where | Notes |
| --- | --- | --- |
| Server data | **TanStack Query** cache | Keys include `organization_id` and the membership. The cache is cleared on organization switch or logout. Stale times are set per resource; optimistic updates only for safe, reversible actions |
| URL state | Router search params | Filters, sort, cursor, selected tab: shareable and back-button friendly |
| Form state | React Hook Form | Validated by Zod. Server Problem Details are mapped to fields by `code` |
| Session and context | `auth` package (React context) | Identity, active membership, locale, direction, capabilities, entitlements, feature flags. Loaded from `GET /me` |
| Ephemeral UI | Component state | Panels, dialogs |

There is **no global client store** (Redux and similar). This avoids a second source of truth for server data, a common failure in data-dense apps.

## 4. API integration

- `api-client` is generated in CI from the backend OpenAPI document. CI fails if the generated client is out of date (ADR-0011).
- **Requests:** same-origin requests with the session cookie (`credentials: 'include'`); a CSRF header from the cookie on unsafe methods; `Accept-Language`; an `Idempotency-Key` (UUID) generated per user action on create and command calls.
- **Errors:**

  | Status | Handling |
  | --- | --- |
  | 401 | Redirect to login, keeping the return URL |
  | 403 / 404 | Neutral "not available" view |
  | 409 / 412 | Conflict dialog: reload or compare (ETag) |
  | 422 | Field errors |
  | 429 | Backoff and a toast |
  | 5xx | Retry, then an error state with the request ID |

- **Pagination:** cursor-based infinite or paged lists; there are no unbounded fetches.
- **Long jobs** (exports, invoice runs, AI generation) return a job resource. The UI polls or listens to SSE for status.

## 5. Authentication flows

- Login (e-mail and password; no MFA since ADR-0058), password reset and invitation acceptance are the allauth-backed endpoints, wrapped in the `auth` package.
- **Step-up re-authentication** is required for privileged actions: role grants, data export, break-glass approval and ownership transfer.
- The **membership switcher** lists the identity's organizations; switching clears the caches. A tenant in another cell redirects to that cell's origin (MULTI_TENANCY §2).

## 6. Permissions in the UI

- `GET /me` returns **capabilities**: permission keys plus scopes and classes, already resolved by the server policy module.
- The UI uses them only to show or hide affordances: buttons, menu items, columns for sensitive classes.
- **The server is always authoritative.** The UI never filters data for security. Masked fields arrive masked (`visible_fields`).

## 7. Core UI building blocks (spec'd in Phase Six)

| Block | Technical choice |
| --- | --- |
| Data grid | TanStack Table with virtualization; server-side sort and filter by allowlisted params; column visibility saved per user (saved views); keyboard navigation; RTL column order |
| Scheduler / timeline (resourcing, Gantt) | Built on the grid plus a virtualized canvas or SVG layer. Library candidates (for example a React Gantt or scheduler) are evaluated for RTL in Phase Six; build if none meets RTL and accessibility |
| Forms | React Hook Form + Zod; bilingual field pairs (`name_en` / `name_ar`) as a single component |
| Charts | ECharts or visx, validated for RTL axis mirroring and Arabic labels (Phase Six spike) |
| Rich text | Constrained editor (Lexical or Tiptap) with sanitized HTML output, bidirectional per paragraph |
| File handling | Direct-to-S3 upload with progress; scan-pending state; previews |
| AI panel | Streaming responses (SSE); facts, calculations, predictions and recommendations rendered distinctly with source links; **proposal cards** with dry-run diff and Confirm/Discard |

## 8. Internationalization and RTL

- `<html lang dir>` is set from the active locale, and the root re-renders on change.
- **Styling:** only logical properties (`ms-`, `me-`, `ps-`, `pe-`, `start`, `end`). A stylelint/eslint rule blocks `left`/`right`, `ml`/`mr` and similar. Direction-sensitive icons come from a mirrored set.
- **Messages:** ICU MessageFormat (FormatJS) with Arabic plural categories. CI fails on missing keys in either locale.
- **Formatting:** `Intl.NumberFormat` and `Intl.DateTimeFormat` with the tenant or user digit preference (Western or Arabic-Indic), currency per document, and optional Hijri display.
- **Mixed-direction text:** user content is rendered with `dir="auto"`. Codes and numbers inside Arabic sentences use `<bdi>`, following the same rule as the PDFs (spike R-6).

## 9. Accessibility (WCAG 2.2 AA)

- Radix primitives for focus management and ARIA.
- Visible focus, keyboard paths for all grid and scheduler actions, reduced-motion support, colour-contrast tokens.
- axe checks in component tests and Playwright, in both directions.

## 10. Performance budgets

| Budget | Target |
| --- | --- |
| Initial JavaScript (staff app, gzip) | ≤ 250 KB for the shell; features are code-split per route |
| Portal initial JavaScript | ≤ 150 KB |
| Largest Contentful Paint (p75, 4G mid-range Android) | ≤ 2.5 s |
| Interaction to Next Paint (p75) | ≤ 200 ms |
| Grid of 10k virtualized rows | 60 fps scroll on a mid-range laptop |

Measured in CI (bundle-size check) and by real-user monitoring through OpenTelemetry web vitals.

## 11. PWA and mobile

- Installable PWA, with a responsive layout down to 360 px.
- Mobile-first flows: time entry, timesheet submit and approve, leave request and approve, client approvals.
- Offline support is limited to drafting time entries, synced when online.

## 12. Security in the browser

- **Content-security policy:** strict (`default-src 'self'`; no inline script or style; connect-src limited to the cell API origin and telemetry). **Trusted Types** are enforced. This carries forward the legacy's strict CSP.
- **Rendering:** no `dangerouslySetInnerHTML` except through the sanitizer component (lint-enforced). This removes the legacy's `innerHTML` pattern (TD-13).
- **Credentials:** session cookies are HttpOnly, so no token is kept in `localStorage`. `localStorage` holds only UI preferences.
- **Supply chain:** dependencies pinned; lockfile audits; Subresource Integrity is not needed because everything is self-hosted.

## 13. Testing

| Level | Tooling | Scope |
| --- | --- | --- |
| Unit and component | Vitest + Testing Library + MSW (generated handlers) | Components, hooks, form schemas, formatters (both locales) |
| Accessibility | axe in component and e2e tests | Every page template, LTR and RTL |
| End-to-end | Playwright against a staging API with seeded two-tenant data | Critical journeys per role (Phase Six user journeys), in Arabic and English |
| Visual regression | Playwright screenshots | Key screens × {en, ar} × {desktop, mobile} |

## 14. Build and delivery

- Vite builds produce immutable, content-hashed assets, deployed to S3 and CloudFront. The HTML is short-cached.
- **Runtime config** (`/config.json`) provides the cell API origin, the telemetry endpoint and feature-flag bootstrap. One build serves all cells.
- Preview environments per pull request (ADR-0011) point at the staging API.
