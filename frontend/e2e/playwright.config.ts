/**
 * End-to-end harness (TEST_STRATEGY §2; FRONTEND_ARCHITECTURE §13). Starts Django on a dedicated e2e database
 * (recreated and seeded on every run) and the production builds of the staff app and the client portal, then runs the suites in
 * desktop and mobile viewports. Visual baselines are per platform; missing ones are written, never silently passed
 * over existing ones.
 */
import { defineConfig, devices } from '@playwright/test';

const UV = process.env.UV ?? 'uv';
// Baselines are kept per rendering platform (S0.5 decision: macOS AND Linux). Linux baselines always come from the
// official Playwright image: in CI the job runs inside it; locally `make e2e-linux` runs the browser inside it
// (PW_REMOTE_WS) and tunnels its localhost back to this machine.
const REMOTE = process.env.PW_REMOTE_WS;
const RENDERING = REMOTE ? 'linux' : process.platform;
const PNPM = process.env.PNPM ?? 'corepack pnpm';
const API_PORT = 8002;
const WEB_PORT = 4173;
const PORTAL_PORT = 4174; // the client portal, its own site (S1.9)

export default defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  snapshotPathTemplate: `{testDir}/__screenshots__/${RENDERING}/{projectName}/{arg}{ext}`,
  globalSetup: './support/global-setup.ts',
  fullyParallel: false,
  workers: 2,
  retries: process.env.CI ? 1 : 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  updateSnapshots: 'missing',
  expect: { toHaveScreenshot: { maxDiffPixelRatio: 0.01, animations: 'disabled' } },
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
        NS_DB_NAME: 'northstar_e2e',
        NS_CACHE_URL: process.env.NS_E2E_CACHE_URL ?? 'redis://127.0.0.1:6379/14',
        VIRTUAL_ENV: '',
      },
      url: `http://127.0.0.1:${API_PORT}/api/v1/health`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: `${PNPM} --filter @northstar/staff build && ${PNPM} --filter @northstar/staff preview --port ${WEB_PORT} --strictPort`,
      cwd: '..',
      env: { NS_API_ORIGIN: `http://127.0.0.1:${API_PORT}` },
      url: `http://localhost:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
    {
      command: `${PNPM} --filter @northstar/portal build && ${PNPM} --filter @northstar/portal preview --port ${PORTAL_PORT} --strictPort`,
      cwd: '..',
      env: { NS_API_ORIGIN: `http://127.0.0.1:${API_PORT}` },
      url: `http://localhost:${PORTAL_PORT}`,
      reuseExistingServer: false,
      timeout: 180_000,
    },
  ],
});
