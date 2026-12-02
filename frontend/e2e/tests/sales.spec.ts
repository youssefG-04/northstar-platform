/**
 * Sales organization (ADR-0029): the report and structure screen in EN/AR x light/dark x desktop/mobile with axe and
 * baselines (Nile Creative, read-only); structure changes as the Delta Studio admin; a representative's narrow view.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { ADMIN_STATE, LOCALES, OWNER_STATE, SALES_STATE, seed, THEMES } from '../support/seed';

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('sales organization', async ({ page }) => {
        await page.clock.setFixedTime(new Date('2026-11-20T10:00:00Z')); // the results month in the screenshot
        await prefer(page, locale, theme);
        await page.goto('/sales');
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        const structure = page.getByRole('list', { name: locale === 'ar' ? 'الهيكل' : 'Structure' });
        await expect(
          structure.getByText(locale === 'ar' ? 'فريق الشركات الصغيرة' : 'SMB team', { exact: true }),
        ).toBeVisible();
        const byTeam = page.getByRole('grid', { name: locale === 'ar' ? 'العملاء حسب الفريق' : 'Clients by team' });
        await expect(byTeam.getByRole('row')).toHaveCount(4); // header + Enterprise, SMB, unassigned
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`sales-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('sales organization: reading', () => {
  test.use({ storageState: OWNER_STATE });

  test('the clients list filters by team', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    await page.getByLabel('Team', { exact: true }).selectOption({ label: 'SMB team' });
    await expect(page).toHaveURL(/team=/);
    const grid = page.getByRole('grid');
    await expect(grid.getByRole('row')).toHaveCount(2);
    await expect(grid.getByRole('link', { name: /Cairo Digital Bank/ })).toBeVisible();
  });
});

test.describe('sales organization: a representative', () => {
  test.use({ storageState: SALES_STATE });

  test('sees only their own figures and no structure tools or export', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/sales');
    await expect(page.getByRole('heading', { name: 'Clients by team' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Add the Sales department' })).toHaveCount(0);
    await page.goto('/clients');
    await expect(page.getByRole('heading', { level: 1, name: 'Clients' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Export' })).toHaveCount(0);
  });
});

test.describe('sales organization: changing the structure (Delta Studio admin)', () => {
  test.use({ storageState: ADMIN_STATE });

  test('build a department and a team, then place a representative', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes the Delta structure');
    await prefer(page, 'en', 'light');
    await page.goto('/sales');
    await page.getByRole('button', { name: 'Add the Sales department' }).click();
    let dialog = page.getByRole('dialog');
    await dialog.getByLabel('Name in English').fill('Delta Sales');
    await dialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText('Delta Sales', { exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Actions for Delta Sales' }).click();
    await page.getByRole('menuitem', { name: 'Add a group or team' }).click();
    dialog = page.getByRole('dialog');
    await dialog.getByLabel('Name in English').fill('Retail team');
    await dialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText('Retail team', { exact: true })).toBeVisible();

    await page.getByRole('button', { name: 'Actions for Retail team' }).click();
    await page.getByRole('menuitem', { name: 'Add a person' }).click();
    dialog = page.getByRole('dialog');
    await dialog.getByLabel('Person').selectOption({ label: seed().sales.email });
    await dialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(
      page.getByRole('list', { name: 'Structure' }).getByRole('listitem').filter({ hasText: 'Retail team' }),
    ).toContainText('1 person');
    await expectAccessible(page);
  });
});
