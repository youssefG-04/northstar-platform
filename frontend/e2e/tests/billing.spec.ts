/**
 * S1.7a: invoice runs and invoices. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner:
 * the invoices, the November run with what it could not bill, and an issued invoice.
 *
 * The journey in Delta Studio, as its finance manager: run invoicing, review the draft and add a line, issue it, and see
 * that it can no longer change and that a second run bills nothing twice.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { FINANCE_STATE, LOCALES, OWNER_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('invoices, a run and an issued invoice', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        const check = async (name: string) => {
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`billing-${name}-${locale}-${theme}.png`, { fullPage: true });
        };
        await page.goto('/invoices');
        const issued = page.getByRole('link', { name: 'NI-INV-2026-0001' }).filter({ visible: true });
        await expect(issued).toBeVisible();
        await expectDirection(page, locale);
        await check('list');

        await page.locator('section a[href^="/invoice-runs/"]').first().click();
        await expect(page.getByText('NI-INV-2026-0001')).toBeVisible();
        await check('run');

        await page.getByRole('link', { name: /NI-INV-2026-0001/ }).click();
        await expect(page.getByRole('heading', { name: 'NI-INV-2026-0001' })).toBeVisible();
        await check('invoice');
      });
    });
  }
}

test.describe('billing: run, review, issue (Delta Studio)', () => {
  test.use({ storageState: FINANCE_STATE });

  test('the finance manager bills what is due, once', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    await prefer(page, 'en', 'light');

    const run = async () => {
      await page.goto('/invoices');
      await page.getByRole('button', { name: 'New invoice run' }).click();
      const dialog = page.getByRole('dialog', { name: 'New invoice run' });
      await expect(dialog.getByRole('button', { name: 'Prepare drafts' })).toBeEnabled();
      await expectAccessible(page);
      await dialog.getByRole('button', { name: 'Prepare drafts' }).click();
      await expect(page.getByRole('heading', { name: /^Invoice run up to/ })).toBeVisible();
    };
    await run();
    await page.getByRole('link', { name: /Cedar Bank/ }).click();

    // Add a line by hand: it needs a reason, and the sourced line keeps its amount.
    await page.getByRole('button', { name: 'Edit lines' }).click();
    await expect(page.getByText(/EGP\s11,400\.00, from the agreement/)).toBeVisible();
    await page.getByRole('button', { name: 'Add a line' }).click();
    const line = page.getByRole('group', { name: 'Line 2' });
    await line.getByLabel('Description (English)').fill('Courier');
    await line.getByLabel(/^Unit price/).fill('100');
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(line.getByText('Enter a value.')).toBeVisible();
    await expectAccessible(page);
    await line.getByLabel('Reason').fill('Agreed by phone');
    await page.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByText('EGP 11,514.00')).toBeVisible();

    await page.getByRole('button', { name: 'Issue invoice' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Issue now' }).click();
    await expect(page.getByText('Issued invoices cannot be edited.')).toBeVisible();
    await expect(page.getByRole('heading', { name: /^DE-INV-\d{4}-\d{4}$/ })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Edit lines' })).toHaveCount(0);
    await expectAccessible(page);

    await run();
    await expect(page.getByRole('link', { name: /Cedar Bank/ })).toHaveCount(0);
  });
});
