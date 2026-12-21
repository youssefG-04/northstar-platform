/**
 * End-to-end harness (TEST_STRATEGY §2; FRONTEND_ARCHITECTURE §13). Starts Django on a dedicated e2e database
 * (recreated and seeded on every run) and the production builds of the staff app and the client portal, then runs the suites in
 * desktop and mobile viewports. Visual baselines are per platform; missing ones are written, never silently passed
 * over existing ones.
 */
import { defineConfig, devices } from '@playwright/test';

import { CSP_REPORTS } from './support/csp';
import { API_PORT, E2E_CACHE_URL, E2E_DB, PORTAL_PORT, WEB_PORT } from './support/slot';

const UV = process.env.UV ?? 'uv';
// Baselines are kept per rendering platform (S0.5 decision: macOS AND Linux). Linux baselines always come from the
// official Playwright image: in CI the job runs inside it; locally `make e2e-linux` runs the browser inside it
// (PW_REMOTE_WS) and tunnels its localhost back to this machine.
const REMOTE = process.env.PW_REMOTE_WS;
const RENDERING = REMOTE ? 'linux' : process.platform;
const PNPM = process.env.PNPM ?? 'corepack pnpm';

export default defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  snapshotPathTemplate: `{testDir}/__screenshots__/${RENDERING}/{projectName}/{arg}{ext}`,
  globalSetup: './support/global-setup.ts',
  globalTeardown: './support/global-teardown.ts',
  fullyParallel: false,
  workers: 2,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  updateSnapshots: 'missing',
  // 0.2% of a screen's pixels (S1.13 part 5b): at 1%, a new navigation entry passed unnoticed (S1.7c)
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.002, animations: 'disabled' } },
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: 'retain-on-failure',
    ...(REMOTE ? { connectOptions: { wsEndpoint: REMOTE, exposeNetwork: '<loopback>' } } : {}),
  },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 800 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  webServer: [
    {
      command: `${UV} run python manage.py e2e_reset --out ../frontend/e2e/.auth/seed.json && ${UV} run python manage.py runserver 127.0.0.1:${API_PORT} --noreload`,
      cwd: '../../backend',
      env: {
        DJANGO_SETTINGS_MODULE: 'northstar.settings.dev',
        NS_DB_NAME: E2E_DB,
        NS_CACHE_URL: E2E_CACHE_URL,
        NS_ALLOW_FIXED_NOW: '1', // a test may fix the server's "now" to the seed's day (devtools/middleware.py)
        NS_AI_LOCAL_PROVIDER: 'rehearsal', // the AI assistant without a model: one tool, one figure (S1.11)
        NS_AI_ANSWER_INLINE: '1', // no worker runs here: questions are answered by the API once saved
        VIRTUAL_ENV: '',
      },
      url: `http://127.0.0.1:${API_PORT}/api/v1/health`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: `${PNPM} --filter @northstar/staff build && ${PNPM} --filter @northstar/staff preview --port ${WEB_PORT} --strictPort`,
      cwd: '..',
      env: { NS_API_ORIGIN: `http://127.0.0.1:${API_PORT}`, NS_CSP_REPORT_FILE: CSP_REPORTS },
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: `${PNPM} --filter @northstar/portal build && ${PNPM} --filter @northstar/portal preview --port ${PORTAL_PORT} --strictPort`,
      cwd: '..',
      env: { NS_API_ORIGIN: `http://127.0.0.1:${API_PORT}`, NS_CSP_REPORT_FILE: CSP_REPORTS },
      url: `http://localhost:${PORTAL_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
