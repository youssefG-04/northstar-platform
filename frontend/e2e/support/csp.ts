/**
 * Content security policy violations (ST-WEB-01). The staff app and the portal run under the enforced policy
 * (tools/security-headers.mjs); `vite preview` appends every violation the browser reports to this file, and the run
 * fails at the end if there is any, whichever test caused it.
 */
import { existsSync, readFileSync, rmSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const CSP_REPORTS = fileURLToPath(new URL('../.auth/csp-violations.ndjson', import.meta.url));

/** Marks the violation tests/security.spec.ts causes on purpose: the browser's report quotes it. */
export const EXPECTED_VIOLATION = 'ns-expected-violation';

export function forgetViolations(): void {
  rmSync(CSP_REPORTS, { force: true });
}

export function violations(): string[] {
  if (!existsSync(CSP_REPORTS)) return [];
  return readFileSync(CSP_REPORTS, 'utf8')
    .split('\n')
    .filter((line) => line && !line.includes(EXPECTED_VIOLATION));
}
