# ADR-0052: Pilot security controls

- **Status:** Accepted (12 Dec 2026, with slice S1.13 part 1, under the continuous-execution mode the user set on 3 Dec 2026). Its decisions (S1.13 decisions 1 to 11) were confirmed by the user on 12 Dec 2026.
- **Rules:** SECURITY_TEST_PLAN §4, R1 (ST-WEB-01, ST-DOS-01, ST-SEC-02, ST-AUD-01, ST-ISO-06, ST-IMP-01, ST-INT-01, ST-AI-08); SECURITY_CONTROLS_MATRIX SC-09, SC-10; DoD-7.
- **Context documents:** SECURITY_ARCHITECTURE §7 (browser security), MULTI_TENANCY_DESIGN §5 (noisy neighbours), ADR-0043 (local only), ADR-0045 (the AI assistant), [R1_SECURITY_ACCEPTANCE](../security/R1_SECURITY_ACCEPTANCE.md).

## Context

Measuring the R1 acceptance list against the code found these gaps:
- the content security policy was report-only, allowed inline styles, and left out the file storage, which the portal's logo and approval images are redirected to;
- there were no API rate limits beyond logins, and no statement timeouts;
- logs could carry the values of a database error (a duplicate e-mail, for example);
- nothing proved that every command is audited, and 12 were not;
- the AI cap stopped questions, but nobody was told it was coming.

## Decision

1. **One content security policy, enforced** (`frontend/tools/security-headers.mjs`):
   - scripts, styles and fonts come only from the app itself, never inline;
   - Trusted Types are required, with no policy, so nothing can write HTML from a string;
   - images and connections may also use the file storage's origin;
   - frames, `<base>`, form targets and plugins are refused.
   The edge in cells sends it (`infra/tofu/modules/cell`, `Content-Security-Policy`; `check:csp` keeps it identical), and so does `vite preview`. The browser tests therefore run every journey under it; any violation is reported to the preview server and fails the run.
2. **Libraries that break the policy are adapted at build time, not allowed:**
   - Radix dialogs lock scrolling through `react-style-singleton`, which writes an inline `<style>`. Every build resolves it to a drop-in that adopts a constructed stylesheet (`packages/ui/src/csp/style-singleton.ts`, `tools/csp-compatible.mjs`);
   - Zod probes `new Function`; it runs jitless (`apps/staff/src/app/csp.ts`).
3. **API rate limits per person and per organization** (`kernel/ratelimit.py`):
   - fixed one-minute windows in Valkey, by default 1,200 requests per membership and 6,000 per organization;
   - a request over a limit gets 429 `rate_limited` with `Retry-After`;
   - when Valkey cannot be reached, requests go through: a limit protects the service, never takes it down;
   - logins keep their own, stricter limits (ST-AUTHN-01).
4. **Statement timeouts:**
   - 5 seconds for a request and 60 seconds for a job, set with each tenant transaction (`SET LOCAL`, so PgBouncer's pooling is safe);
   - a cancelled statement answers 503 `busy` with `Retry-After`, never a 500.
5. **Logs are scrubbed** of e-mail addresses, runs of 9 or more digits (phone, national ID and card numbers), the values in a constraint error's `DETAIL` and `Key (...)=(...)`, in the message, the traceback and the stack (`kernel/logs.py`). Ids are kept, so a log still leads to its record.
6. **The audit coverage test** (`tests/audit_coverage.py`) watches the whole backend suite. Every API command that changed data must write an audit event in at least one request, or be listed with its reason. It is enforced in `make backend-test`. The 12 missing events were added: draft edits of proposals, agreements and change orders; deliverable edits and comments (who and for whom, not the text); expenses drafted and edited; file uploads completed; dependencies removed. Listed as not audited:
   - one's own language and theme;
   - reading notifications;
   - a running timer (its time is audited when it stops);
   - questions to the AI assistant, which are private to the person and kept in the assistant's own tool-call log and usage (ADR-0045);
   - the isolation suite's test-only app.
7. **Cache keys name their organization**, and only three modules may use the cache (`test_ST_ISO_06_every_cache_key_names_its_organization`).
8. **The legacy toolkit opens legacy databases read-only** and fails safely on a malformed file (`test_legacy_source.py`). It is not sandboxed or resource-limited, because in R1 an operator runs it on a copy; nobody uploads a legacy file to the app. If that ever changes, this decision is revisited.
9. **ST-INT-01 does not apply in R1:** no provider calls back into Northstar and there is no OAuth sign-in. It applies with the first real provider (the tax authority's e-invoicing).
10. **AI spend alerts:** when an organization's monthly questions and receipt readings reach 80% and then 100% of its cap, every Owner hears once each month, in the app and by e-mail in their language (`ai.cap_threshold`).
11. **Staging means the local stack** while Northstar stays local (ADR-0043): G-REL-1 and the DAST run against `make up` and the preview builds. G-REL-7 (a canary) cannot run without hosting and is recorded as not applicable until hosting is approved.

## Consequences

- An inline style or script in our code, or in a new library, fails the browser tests before it reaches anyone.
- A new command that forgets its audit event fails the gate. A new route that is not audited must say why in the list.
- A burst from one person or one organization is stopped at 1,200 or 6,000 requests a minute. Pilot traffic is far below that (PT-1 plans 200 users). PT-4 (S1.13 part 3) measures fairness and may tune the limits. It kept them, and added limits on what an organization has served at once and on its exports (ADR-0055).
- A request whose query runs past 5 seconds fails with `busy`; slow reports belong in read models or jobs.
