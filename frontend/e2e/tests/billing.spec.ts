/**
 * S1.7: invoice runs, invoices and payments. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner:
 * the invoices, the November run with what it could not bill, a paid invoice, what clients owe and a payment.
 *
 * The journey in Delta Studio, as its finance manager: run invoicing, review the draft and add a line, issue it, and see
 * that it can no longer change and that a second run bills nothing twice. Then take a payment and credit the rest.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, stateOf, THEMES } from '../support/seed';
import { money, pattern, text } from '../support/text';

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

for (const locale of LOCALES) {
  test.describe(`billing: run, review, issue (Delta Studio) ${locale}`, () => {
    test.use({ storageState: stateOf('finance', locale) });
    const t = (key: string, values?: Record<string, string | number>) => text(locale, key, values);

    test('the finance manager bills what is due, once', async ({ page }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      // About twenty steps and eight accessibility scans: 12 s on macOS, 24 s on the Linux browser server, too close
      // to the 30 s default.
      test.slow();
      await prefer(page, locale, 'light');

      const run = async () => {
        await page.goto('/invoices');
        await page.getByRole('button', { name: t('billing.run.new') }).click();
        const dialog = page.getByRole('dialog', { name: t('billing.run.new') });
        await expect(dialog.getByRole('button', { name: t('billing.run.start') })).toBeEnabled();
        await expectAccessible(page);
        await dialog.getByRole('button', { name: t('billing.run.start') }).click();
        await expect(page.getByRole('heading', { name: pattern(locale, 'billing.run.title') })).toBeVisible();
      };
      await run();
      const client = locale === 'ar' ? 'بنك الأرز' : 'Cedar Bank';
      await page.getByRole('link', { name: new RegExp(client) }).click();

      // Add a line by hand: it needs a reason, and the sourced line keeps its amount.
      await page.getByRole('button', { name: t('billing.editLines') }).click();
      await expect(page.getByText(t('billing.sourced', { amount: money(locale, 1_140_000) }))).toBeVisible();
      await page.getByRole('button', { name: t('billing.addLine') }).click();
      const line = page.getByRole('group', { name: t('billing.line', { n: 2 }) });
      await line.getByLabel(t('billing.descriptionEn')).fill('Courier');
      await line.getByLabel(pattern(locale, 'billing.price')).fill('100');
      await page.getByRole('button', { name: t('common.save') }).click();
      await expect(line.getByText(t('form.required'))).toBeVisible();
      await expectAccessible(page);
      await line.getByLabel(t('billing.reason')).fill('Agreed by phone');
      await page.getByRole('button', { name: t('common.save') }).click();
      await expect(page.getByText(money(locale, 1_151_400))).toBeVisible();

      // E-invoicing is on: the tax authority needs the client's address first.
      await expect(page.getByRole('button', { name: t('billing.issue') })).toHaveCount(0);
      await page.getByRole('button', { name: t('einvoice.client') }).click();
      const details = page.getByRole('dialog', { name: t('einvoice.client') });
      await details.getByRole('button', { name: t('common.save') }).click();
      await expect(details.getByText(t('form.required'))).toHaveCount(4);
      for (const [label, value] of [
        ['einvoice.governorate', 'Cairo'],
        ['einvoice.city', 'Nasr City'],
        ['einvoice.street', 'Abbas El Akkad'],
        ['einvoice.building', '4'],
      ] as const)
        await details.getByLabel(t(label)).fill(value);
      await expectAccessible(page);
      await details.getByRole('button', { name: t('common.save') }).click();

      await page.getByRole('button', { name: t('billing.issue') }).click();
      await page
        .getByRole('dialog')
        .getByRole('button', { name: t('billing.issueNow') })
        .click();
      await expect(page.getByText(t('billing.locked'))).toBeVisible();
      await expect(page.getByRole('heading', { name: /^DE-INV-\d{4}-\d{4}$/ })).toBeVisible();
      await expect(page.getByRole('button', { name: t('billing.editLines') })).toHaveCount(0);
      await expectAccessible(page);

      const invoice = page.url();

      // It can be sent once the tax authority has accepted it (N-8).
      await expect(page.getByRole('button', { name: t('billing.send') })).toHaveCount(0);
      await page.getByRole('button', { name: t('einvoice.record') }).click();
      const answer = page.getByRole('dialog', { name: pattern(locale, 'einvoice.answer') });
      await answer.getByRole('radio', { name: t('einvoice.status.rejected') }).click();
      await answer.getByLabel(t('einvoice.why')).fill('Unknown item code');
      await expectAccessible(page);
      await answer.getByRole('button', { name: t('common.save') }).click();
      await page.getByRole('button', { name: t('einvoice.retry') }).click();
      await page.getByRole('button', { name: t('einvoice.record') }).click();
      await answer.getByLabel(t('einvoice.authorityId')).fill('TZRKK8MFZCPSTW9XCYWBMKME12');
      await answer.getByRole('button', { name: t('common.save') }).click();
      await expect(page.getByRole('button', { name: t('billing.send') })).toBeVisible();

      await run();
      await expect(page.getByRole('link', { name: new RegExp(client) })).toHaveCount(0);

      // The client pays 10,000 of the 11,514; more than is owed is refused (L-14).
      await page.goto(invoice);
      await page.getByRole('button', { name: t('billing.pay.record') }).click();
      const payment = page.getByRole('dialog', { name: t('billing.pay.record') });
      await payment.getByLabel(t('billing.pay.amount')).fill('10000');
      await payment.getByLabel(t('billing.pay.reference')).fill('TRX-55');
      await payment.getByLabel(/^DE-INV/).fill('12000');
      await payment.getByRole('button', { name: t('billing.pay.save') }).click();
      await expect(payment.getByText(t('crm.error.above_balance'))).toBeVisible();
      await expectAccessible(page);
      await payment.getByLabel(/^DE-INV/).fill('10000');
      await payment.getByRole('button', { name: t('billing.pay.save') }).click();
      await expect(page.getByText(t('billing.status.partly'))).toBeVisible();

      // The rest is credited (N-9).
      await page.getByRole('button', { name: t('billing.credit.new') }).click();
      const credit = page.getByRole('dialog', { name: t('billing.credit.new') });
      await credit.getByLabel(/^Launch instalment/).fill('1514');
      await credit.getByLabel(t('billing.reason')).fill('Agreed discount');
      await expectAccessible(page);
      await credit.getByRole('button', { name: t('billing.credit.issue') }).click();
      const settled = page.getByRole('region', { name: t('billing.settled') });
      await expect(settled.getByText(/^DE-CN-/)).toBeVisible();
      await expect(page.getByRole('button', { name: t('billing.credit.new') })).toHaveCount(0);
      await expectAccessible(page);
    });
  });
}
