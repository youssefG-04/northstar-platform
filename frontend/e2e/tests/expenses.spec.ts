/**
 * S1.7c: expenses. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner, who approves them.
 *
 * The journey in Delta Studio: the sales rep records an expense with its receipt, which goes straight to storage, and
 * sends it; the finance manager approves it from the approvals inbox.
 *
 * Reading a receipt (S1.11 part 3), in EN and AR: with AI on, a photo of the receipt fills the form, which the person
 * then checks. The reading is stubbed (this stack runs no file scanner, and no model); the backend tests read real
 * stored receipts.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { FINANCE_STATE, LOCALES, OWNER_STATE, SALES_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');
const PNG = Buffer.from(
  '89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c63f8cfc0f01f0005000201e2' +
    '21bc330000000049454e44ae426082',
  'hex',
); // one transparent pixel
const READ = {
  en: { action: 'Fill in from the receipt', done: 'Filled in from the receipt. Check every field before you save.' },
  ar: { action: 'املأ من الإيصال', done: 'مُلئت الحقول من الإيصال. راجع كل حقل قبل الحفظ.' },
} as const;

for (const locale of LOCALES) {
  test(`a photo of the receipt fills the form (${locale})`, async ({ browser }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run per language');
    const context = await browser.newContext({ storageState: OWNER_STATE });
    const page = await context.newPage();
    await page.clock.setFixedTime(FIXED);
    await prefer(page, locale, 'light');
    await page.route('**/api/v1/ai/status', (route) =>
      route.fulfill({
        json: { state: 'ready', provider: 'local', model: 'qwen3:8b', used: 3, cap: 40, resets_on: '2026-12-01' },
      }),
    );
    let asked: unknown = null;
    await page.route('**/api/v1/ai/receipts/read', (route) => {
      asked = route.request().postDataJSON();
      return route.fulfill({
        json: {
          read_by: 'model',
          merchant: 'Nile Taxi',
          spent_on: '2026-11-19',
          amount: '245.50',
          currency: 'EGP',
          category: 'meals',
        },
      });
    });
    await page.goto('/expenses');
    await page.getByRole('button', { name: locale === 'ar' ? 'مصروف جديد' : 'New expense' }).click();
    const form = page.getByRole('dialog');
    await expect(form.getByRole('button', { name: READ[locale].action })).toHaveCount(0); // nothing to read yet
    await form.locator('input[type=file]').setInputFiles({ name: 'taxi.png', mimeType: 'image/png', buffer: PNG });
    await form.getByRole('button', { name: READ[locale].action }).click();
    await expect(form.getByRole('status').filter({ hasText: READ[locale].done })).toBeVisible();
    expect(asked).toEqual({ file_id: expect.any(String) });
    await expect(form.locator('#expense-description')).toHaveValue('Nile Taxi');
    await expect(form.locator('#expense-amount')).toHaveValue('245.50');
    await expect(form.locator('#expense-date')).toHaveValue('2026-11-19');
    await expect(form.locator('#expense-category')).toHaveValue('meals');
    await expect(form.locator('#expense-currency')).toHaveValue('EGP');
    await expectDirection(page, locale);
    await expectAccessible(page);
    await context.close();
  });
}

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
