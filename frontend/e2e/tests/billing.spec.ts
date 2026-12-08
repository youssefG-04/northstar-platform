/**
 * S1.7: invoice runs, invoices and payments. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner:
 * the invoices, the November run with what it could not bill, a paid invoice, what clients owe and a payment.
 *
 * The journey in Delta Studio, as its finance manager: run invoicing, review the draft and add a line, issue it, and see
 * that it can no longer change and that a second run bills nothing twice. Then take a payment and credit the rest.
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

        await page.goto('/payments');
        await expect(page.getByText('NBE-18477').filter({ visible: true }).first()).toBeVisible();
        await check('payments');
        await page.getByRole('button', { name: 'NBE-18477' }).filter({ visible: true }).click();
        await expect(page.getByRole('dialog').getByRole('textbox').first()).toBeVisible();
        await check('payment');
      });
    });
  }
}

test.describe('billing: run, review, issue (Delta Studio)', () => {
  test.use({ storageState: FINANCE_STATE });

  test('the finance manager bills what is due, once', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    // About twenty steps and eight accessibility scans: 12 s on macOS, 24 s on the Linux browser server, too close to
    // the 30 s default.
    test.slow();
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

    // E-invoicing is on: the tax authority needs the client's address first.
    await expect(page.getByRole('button', { name: 'Issue invoice' })).toHaveCount(0);
    await page.getByRole('button', { name: "Client's tax details" }).click();
    const details = page.getByRole('dialog', { name: "Client's tax details" });
    await details.getByRole('button', { name: 'Save' }).click();
    await expect(details.getByText('Enter a value.')).toHaveCount(4);
    for (const [label, value] of [
      ['Governorate', 'Cairo'],
      ['City or district', 'Nasr City'],
      ['Street', 'Abbas El Akkad'],
      ['Building', '4'],
    ] as const)
      await details.getByLabel(label).fill(value);
    await expectAccessible(page);
    await details.getByRole('button', { name: 'Save' }).click();

    await page.getByRole('button', { name: 'Issue invoice' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Issue now' }).click();
    await expect(page.getByText('Issued invoices cannot be edited.')).toBeVisible();
    await expect(page.getByRole('heading', { name: /^DE-INV-\d{4}-\d{4}$/ })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Edit lines' })).toHaveCount(0);
    await expectAccessible(page);

    const invoice = page.url();

    // It can be sent once the tax authority has accepted it (N-8).
    await expect(page.getByRole('button', { name: 'Email to client' })).toHaveCount(0);
    await page.getByRole('button', { name: 'Record answer' }).click();
    const answer = page.getByRole('dialog', { name: /^Tax authority's answer/ });
    await answer.getByRole('radio', { name: 'Rejected' }).click();
    await answer.getByLabel('Reason given').fill('Unknown item code');
    await expectAccessible(page);
    await answer.getByRole('button', { name: 'Save' }).click();
    await page.getByRole('button', { name: 'Submit again' }).click();
    await page.getByRole('button', { name: 'Record answer' }).click();
    await answer.getByLabel('Registration number (UUID)').fill('TZRKK8MFZCPSTW9XCYWBMKME12');
    await answer.getByRole('button', { name: 'Save' }).click();
    await expect(page.getByRole('button', { name: 'Email to client' })).toBeVisible();

    await run();
    await expect(page.getByRole('link', { name: /Cedar Bank/ })).toHaveCount(0);

    // The client pays 10,000 of the 11,514; more than is owed is refused (L-14).
    await page.goto(invoice);
    await page.getByRole('button', { name: 'Record payment' }).click();
    const payment = page.getByRole('dialog', { name: 'Record payment' });
    await payment.getByLabel('Amount received').fill('10000');
    await payment.getByLabel('Reference').fill('TRX-55');
    await payment.getByLabel(/^DE-INV/).fill('12000');
    await payment.getByRole('button', { name: 'Save payment' }).click();
    await expect(payment.getByText('This is more than the invoice still owes.')).toBeVisible();
    await expectAccessible(page);
    await payment.getByLabel(/^DE-INV/).fill('10000');
    await payment.getByRole('button', { name: 'Save payment' }).click();
    await expect(page.getByText('Partly paid')).toBeVisible();

    // The rest is credited (N-9).
    await page.getByRole('button', { name: 'Create credit note' }).click();
    const credit = page.getByRole('dialog', { name: 'Create credit note' });
    await credit.getByLabel(/^Launch instalment/).fill('1514');
    await credit.getByLabel('Reason').fill('Agreed discount');
    await expectAccessible(page);
    await credit.getByRole('button', { name: 'Issue credit note' }).click();
    const settled = page.getByRole('region', { name: 'Payments and credit notes' });
    await expect(settled.getByText(/^DE-CN-/)).toBeVisible();
    await expect(page.getByRole('button', { name: 'Create credit note' })).toHaveCount(0);
    await expectAccessible(page);
  });
});
