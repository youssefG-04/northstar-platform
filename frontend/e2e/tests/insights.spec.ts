/**
 * S1.10: Insights. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner, for November
 * 2026: profitability by project (a costed project, one whose time has no standard cost, and fees not tied to one
 * project, each saying why a figure is missing instead of showing zero: L-15, N-17), project budgets and retainer
 * allowances (FR-ANA-02), and utilization by person (FR-ANA-03). The read models are built by the seed at a fixed time.
 *
 * Access in Delta Studio: a sales rep reads agreements but not projects or cost, so Insights offers only retainers, and
 * profitability is refused.
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, SALES_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE, timezoneId: 'Africa/Cairo' });

      const check = async (page: Page, name: string) => {
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`insights-${name}-${locale}-${theme}.png`, { fullPage: true });
      };

      test('profitability by project', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/insights');
        await page.locator('#profit-by').selectOption('project');
        await expect(page.getByRole('link', { name: /Ramadan launch/ }).filter({ visible: true })).toBeVisible();
        await expect(page.getByRole('link', { name: /Website care/ }).filter({ visible: true })).toBeVisible();
        await check(page, 'profitability');
      });

      test('budgets and retainers', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/insights?view=burn');
        await expect(page.getByRole('meter', { name: /Ramadan launch/ })).toBeVisible();
        await expect(page.getByRole('meter', { name: /Social media retainer/ })).toBeVisible();
        await check(page, 'burn');
      });

      test('utilization by person', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/insights?view=utilization');
        await expect(page.getByText('colleague08@e2e.test').filter({ visible: true }).first()).toBeVisible();
        await check(page, 'utilization');
      });
    });
  }
}

test.describe('insights: what a sales rep may see (Delta Studio)', () => {
  test.use({ storageState: SALES_STATE });

  test('retainers only; profitability is refused', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run is enough');
    await prefer(page, 'en', 'light');
    await page.goto('/insights?view=profitability');
    const tabs = page.getByRole('navigation', { name: 'Insights' }).getByRole('button');
    await expect(tabs).toHaveText(['Budgets and retainers']);
    await expect(page.getByRole('heading', { name: 'Retainer allowances this period' })).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Project budgets' })).toHaveCount(0);
    await expectAccessible(page);
    expect((await page.request.get('/api/v1/analytics/profitability')).status()).toBe(403);
    const projects = await page.request.get('/api/v1/analytics/burn?kind=project');
    expect(await projects.json()).toEqual([]); // no project scope: nothing, not an error
  });
});
