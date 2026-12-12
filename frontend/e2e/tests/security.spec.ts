/**
 * ST-WEB-01: names and free text holding script render as text. The apps run under the enforced content security
 * policy (Trusted Types required; support/csp.ts fails the run on any violation), and React never writes a string as
 * HTML. Runs as Delta Studio's sales rep, whose clients change no baseline.
 */
import { expect, test, type Page } from '@playwright/test';

import { EXPECTED_VIOLATION } from '../support/csp';
import { prefer } from '../support/fixtures';
import { SALES_STATE } from '../support/seed';

const CORPUS = [
  `<img src=x onerror="window.__xss=1">`,
  `"><svg onload="window.__xss=1">`,
  `<script>window.__xss=1</script>`,
  `javascript:window.__xss=1`,
  `<a href="javascript:window.__xss=1">اضغط هنا</a>`,
  `{{constructor.constructor('window.__xss=1')()}}`,
];

async function post(page: Page, url: string, data: unknown): Promise<{ id: string }> {
  const csrf = (await page.context().cookies()).find((c) => c.name === 'csrftoken')?.value ?? '';
  const response = await page.request.post(url, {
    data,
    headers: { 'X-CSRFToken': csrf, 'Content-Type': 'application/json' },
  });
  expect(response.status()).toBe(201);
  return (await response.json()) as { id: string };
}

test.describe('security: script in names and notes stays text', () => {
  test.use({ storageState: SALES_STATE });

  test('a client, its contact and its notes', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    const marker = Math.random().toString(36).slice(2, 8);
    for (const [n, payload] of CORPUS.entries()) {
      const company = await post(page, '/api/v1/companies', {
        name: { en: `${payload} ${marker}-${n}`, ar: `${marker}-${n} ${payload}` },
        notes: payload,
      });
      await post(page, '/api/v1/contacts', {
        company_id: company.id,
        name: payload,
        job_title: payload,
        notes: payload,
      });
      await page.goto(`/clients/${company.id}`);
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(`${payload} ${marker}-${n}`);
      await expect(page.getByText(payload, { exact: true }).first()).toBeVisible();
    }
    await page.goto(`/clients?q=${marker}`);
    await expect(page.getByRole('grid').getByRole('row')).toHaveCount(CORPUS.length + 1);
    for (const locale of ['ar', 'en'] as const) {
      await prefer(page, locale, 'dark');
      await page.reload();
      await expect(page.getByRole('grid')).toBeVisible();
    }
    expect(await page.evaluate(() => (window as { __xss?: number }).__xss)).toBeUndefined();
  });

  test('the policy is enforced and a string cannot become HTML', async ({ page }) => {
    const response = await page.goto('/clients');
    const policy = response?.headers()['content-security-policy'] ?? '';
    expect(policy).toContain("require-trusted-types-for 'script'");
    expect(policy).not.toContain('unsafe-inline');
    const refused = await page.evaluate((marker) => {
      try {
        document.body.insertAdjacentHTML('beforeend', `<!--${marker}--><img src=x onerror="window.__xss=1">`);
        return false;
      } catch {
        return true;
      }
    }, EXPECTED_VIOLATION);
    expect(refused).toBe(true);
  });
});
