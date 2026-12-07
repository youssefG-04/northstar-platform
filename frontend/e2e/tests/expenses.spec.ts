/**
 * S1.7c: expenses. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner, who approves them.
 *
 * The journey in Delta Studio: the sales rep records an expense with its receipt, which goes straight to storage, and
 * sends it; the finance manager approves it from the approvals inbox.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { FINANCE_STATE, LOCALES, OWNER_STATE, SALES_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('expenses, one to decide and the form', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        const check = async (name: string) => {
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`expenses-${name}-${locale}-${theme}.png`, { fullPage: true });
        };
        await page.goto('/expenses');
        const waiting = page.getByRole('link', { name: 'Product samples' }).filter({ visible: true });
        await expect(waiting).toBeVisible();
        await expectDirection(page, locale);
        await check('list');

        await waiting.click();
        await expect(page.getByRole('dialog').getByText('Website care')).toBeVisible();
        await check('detail');
        await page.keyboard.press('Escape');

        await page.getByRole('link', { name: 'Parking at the client' }).filter({ visible: true }).click();
        await expect(page.getByRole('dialog').locator('#expense-currency')).toHaveValue('EGP');
        await check('form');
      });
    });
  }
}

test('an expense with its receipt is sent and approved (Delta Studio)', async ({ browser }, info) => {
  test.skip(info.project.name !== 'desktop', 'one run: it changes data');

  const repContext = await browser.newContext({ storageState: SALES_STATE });
  const rep = await repContext.newPage();
  await prefer(rep, 'en', 'light');
  await rep.goto('/expenses');
  await rep.getByRole('button', { name: 'New expense' }).click();
  const form = rep.getByRole('dialog', { name: 'New expense' });
  await form.getByLabel('Description').fill('Train to Alexandria');
  await form.getByLabel('Amount').fill('320');
  await form.getByRole('button', { name: 'Send for approval' }).click();
  await expect(form.getByText('Attach the receipt, or say why there is none.')).toBeVisible();

  await form.getByLabel(/Choose file/).setInputFiles({
    name: 'ticket.pdf',
    mimeType: 'application/pdf',
    buffer: Buffer.from('%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n'),
  });
  await expect(form.getByText('ticket.pdf is attached.')).toBeVisible();
  await expectAccessible(rep);
  await form.getByRole('button', { name: 'Send for approval' }).click();
  await expect(form).toBeHidden();
  // The first attempt kept a draft, and the second sent that one: there is one expense.
  await expect(rep.getByRole('link', { name: 'Train to Alexandria' })).toHaveCount(1);
  await expect(rep.getByText('Waiting for approval')).toBeVisible();

  const financeContext = await browser.newContext({ storageState: FINANCE_STATE });
  const finance = await financeContext.newPage();
  await prefer(finance, 'en', 'light');
  await finance.goto('/approvals');
  const card = finance.getByRole('listitem').filter({ hasText: 'Train to Alexandria' }).first();
  await card.getByRole('link', { name: /Train to Alexandria/ }).click();
  const detail = finance.getByRole('dialog', { name: 'Train to Alexandria' });
  await expect(detail.getByRole('link', { name: 'Receipt' })).toBeVisible();
  await detail.getByRole('link', { name: 'Decide in Approvals' }).click();
  await card.getByRole('button', { name: 'Approve' }).click();
  await expect(card).toHaveCount(0);

  await rep.reload();
  await expect(rep.getByText('Approved', { exact: true })).toBeVisible();
  await repContext.close();
  await financeContext.close();
});
