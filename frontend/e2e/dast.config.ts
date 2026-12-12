/**
 * The DAST baseline (ST-DAST-01, G-REL-2; `make dast`). The browser tests' servers and sign-in, in slot 1 (its own
 * ports, database and cache), and one "test" that runs OWASP ZAP's passive baseline against the staff app, the client
 * portal and the API, signed in. The run fails on any high-risk alert; every report is kept in .local/dast.
 */
import { defineConfig } from '@playwright/test';

import base from './playwright.config';

export default defineConfig({
  ...base,
  testDir: './dast',
  testMatch: '*.dast.ts',
  outputDir: './test-results/dast',
  reporter: [['list']],
  retries: 0,
  workers: 1,
  timeout: 90 * 60_000,
  projects: [{ name: 'dast' }],
});
