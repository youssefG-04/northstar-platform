# Automated quality gates

This document specifies the gates the CI/CD pipeline enforces (ADR-0011). A gate **blocks** progression; a report is informational.

Thresholds come from [TEST_STRATEGY.md](TEST_STRATEGY.md), [../security/SECURITY_TEST_PLAN.md](../security/SECURITY_TEST_PLAN.md) and the NFRs.

## 1. Pull request (blocks merge)

| Gate | Check | Threshold |
| --- | --- | --- |
| G-PR-1 | Format and lint: ruff, eslint and prettier, logical-CSS rule, icon-mirroring flag, no hard-coded colours | 0 errors |
| G-PR-2 | Type checks: mypy/pyright (strict for domain and application), `tsc --noEmit` | 0 errors |
| G-PR-3 | Unit + application + component tests | 100% pass; no new quarantined tests without a ticket |
| G-PR-4 | Coverage | Domain and application ≥ 85% and no drop of more than 0.5 pp; `packages/ui` ≥ 80% |
| G-PR-5 | **Isolation suite** (generated routes × methods × roles, two tenants) + R-1..R-3 regressions | 100% pass; 100% route coverage |
| G-PR-6 | **Rule-ID coverage:** every active catalogue rule for released and current-release milestones has at least one passing test named with its ID; `check_catalogue.py` passes | 100% |
| G-PR-7 | Architecture tests: module import boundaries; every endpoint calls the policy layer; every tenant table has RLS forced and composite FKs | 0 violations |
| G-PR-8 | API contract: OpenAPI diff (breaking changes need a version bump); generated client up to date; portal schema allowlist | 0 unapproved breaking changes |
| G-PR-9 | Query budgets on list endpoints; no unbounded queries | Within the budget per endpoint |
| G-PR-10 | Migration safety: lint (no table rewrites, concurrent indexes, lock timeouts) + dry run on a production-like schema | Pass |
| G-PR-11 | Security: custom and community Semgrep; pip-audit and npm audit (high or critical with a fix available); secret scan; IaC scan; image scan | 0 blocking findings |
| G-PR-12 | Frontend: bundle-size budget per route; axe clean on changed pages; visual diffs approved (EN/AR × light/dark × desktop/mobile) | Within budget; diffs approved |
| G-PR-13 | Translations: no missing keys in `en` or `ar` | 0 missing |
| G-PR-14 | E2E smoke on the preview environment (★ journeys, EN + AR) | 100% pass |
| G-PR-15 | AI evals (only when prompts, tools, model config or AI code change) | Thresholds met; ≤ 2 pp drop on any metric; safety subsets 100% |

### Running the gates locally (from 7 Dec 2026)

- `make quick` (with `TESTS=tests/test_x.py`) is the fast loop while building: lint, types, the named backend tests and the frontend unit tests. It is **not** a gate.
- `make gate` runs everything above before a push to `main`: `make ci` (backend tests in parallel, macOS screenshots run once) and then the Linux screenshots (`make e2e-linux`). Nothing is skipped.
- Backend tests run in parallel with pytest-xdist (`TEST_WORKERS`, default 4; whole files per worker). Each worker has its own database (`test_northstar_gwN`) and its own Valkey database, so the isolation and pooler suites run unchanged.
- Two e2e runs can go side by side, from two worktrees: `NS_E2E_SLOT=1` moves the ports, the e2e database and its cache, and `PW_SERVER_PORT` moves the Linux browser server.

## 2. Main branch (blocks deploy to staging)

| Gate | Check |
| --- | --- |
| G-MAIN-1 | Full PR gate re-run on the merge commit |
| G-MAIN-2 | Container build reproducible; image signed; SBOM published |
| G-MAIN-3 | Database migration applied to the staging snapshot; post-migration integrity and RLS checks |

## 3. Release to production, per cell (blocks promotion)

| Gate | Check |
| --- | --- |
| G-REL-1 | Full E2E suite (all journeys, EN + AR) on staging: 100% pass |
| G-REL-2 | DAST baseline (authenticated): no high findings |
| G-REL-3 | Security acceptance for the release (SECURITY_TEST_PLAN §4); pentest gate for R2 (GA) |
| G-REL-4 | Performance: PT scenarios for changed areas; no p95 regression of more than 10% vs the last baseline (checked by `make perf` against docs/quality/performance-baseline.json, with a 10 ms noise floor: ADR-0054) |
| G-REL-5 | Restore drill passed within the current quarter (on this Mac `make restore-drill`, recorded in docs/quality/RESTORE_DRILLS.md: ADR-0056) |
| G-REL-6 | Product acceptance sign-off (ACCEPTANCE_CRITERIA DoD-11) and release notes (EN/AR) |
| G-REL-7 | Canary: 10% of traffic for ≥ 30 min with no SLO burn. Automatic rollback otherwise |

## 4. Nightly and weekly (reports; repeated failure opens a P1 ticket)

| Report | Check | Alert |
| --- | --- | --- |
| Mutation testing | Domain modules | Score below target for 3 consecutive nights |
| Live provider sandboxes | E-invoicing, connector and accounting sandboxes | Any failure |
| Dependency advisories | New advisories against the locked dependency set | Any high or critical |
| Read-model reconciliation | Drift in staging | Any drift |
| AI evals | Full sets (cost-capped) | Any metric below its release threshold |

## 5. Waivers

- A blocking gate can be waived only with:
  - a ticket;
  - an owner;
  - an expiry of ≤ 14 days;
  - approval from the engineering lead and, for security gates, the security owner.
- Waivers are listed in the release notes. **Isolation (G-PR-5), rule-ID coverage (G-PR-6) and security secret or SAST blockers cannot be waived.**

## 6. Quality dashboard (tracked per release)

The release review covers:

- pass rates by level;
- flaky-test count;
- rule-ID coverage;
- mutation score;
- p95 trends;
- open security findings by severity;
- AI eval scores;
- escaped defects (found in production) per module, with the rule ID they violated.
