# ADR-0004: Frontend as a React + TypeScript single-page app

- **Status:** Accepted (Gate 4 proposal)

## Context

The evaluation is in TECHNOLOGY_STACK_EVALUATION §3. Weighted scores: React SPA 4.60, Next.js 4.20.

The app and the client portal are both behind a login, with no search-engine needs. The UI is data-dense: grids, schedulers and dashboards. It must have full RTL parity.

## Decision

- **Core:** a React and TypeScript single-page app, built with Vite and served as static assets from a CDN.
- **Routing and server state:** TanStack Router (or React Router) and TanStack Query.
- **API client:** generated from OpenAPI (ADR-0019).
- **Forms:** React Hook Form with Zod, using schemas aligned with the API.
- **Components:** accessible headless primitives (Radix) and our own design system (Phase Six).
- **Styling:** Tailwind CSS restricted to **logical properties**, enforced by a lint rule. TanStack Table with virtualization for grids.
- **i18n:** FormatJS (ICU MessageFormat, Arabic plurals); see ADR-0020.
- **Apps:**
  - The **staff app** and the **client portal** are separate entry points.
  - They share the design system.
  - Each has its own route tree and bundle, and the portal bundle contains no internal-only code.
- **Mobile:** a responsive progressive web app. There are no native apps before R4.
- **Testing:** Vitest and Testing Library for components; Playwright for end-to-end tests in both languages; visual regression on key screens in LTR and RTL.

## Alternatives considered

- **Next.js:** server rendering, a Node runtime and a backend-for-frontend layer bring no benefit here. Next.js may be used for the public marketing site only.
- **Vue, Angular, SvelteKit:** smaller ecosystems or hiring pools for our component needs.

## Consequences

- One security boundary (the API).
- The first load is heavier than with server rendering. Mitigations: code-splitting and CDN caching.
