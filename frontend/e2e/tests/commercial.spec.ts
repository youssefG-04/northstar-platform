/**
 * S1.4: proposals and the client decision page in EN/AR x light/dark x desktop/mobile (axe, baselines), then the
 * journey in Delta Studio: the sales rep builds and submits a proposal (server totals), the client accepts another one
 * through the single-use link (L-8), and the accepted proposal becomes an agreement (L-9, confirmation).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { delta, LOCALES, OWNER_STATE, seed, stateOf, THEMES } from '../support/seed';
import { amount, text } from '../support/text';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.describe('signed in', () => {
        test.use({ storageState: OWNER_STATE });

        test('proposals list', async ({ page }) => {
          await page.clock.setFixedTime(FIXED);
          await prefer(page, locale, theme);
          await page.goto('/proposals');
          await expect(page.getByRole('grid').getByRole('row')).toHaveCount(3); // header + 2 seeded proposals
          await expectDirection(page, locale);
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`proposals-${locale}-${theme}.png`, { fullPage: true });
        });

        test('proposal builder with a discount above the threshold', async ({ page }) => {
          await page.clock.setFixedTime(FIXED);
          await prefer(page, locale, theme);
          await page.goto('/proposals');
          await page.getByRole('link', { name: /NI-PR-2026-0001/ }).click();
          await expect(page.getByRole('heading', { level: 1, name: 'Ramadan campaign' })).toBeVisible();
          // L-7: the server's totals carry the warning (10% on the first line, threshold 3%).
          const warning = locale === 'ar' ? 'أعلى من الحد المسموح' : 'above the';
          await expect(page.getByRole('status').filter({ hasText: warning })).toBeVisible();
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`proposal-${locale}-${theme}.png`, { fullPage: true });
        });
      });

      test('client decision page (no sign-in)', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto(`/decide/${seed().commercial.view_token}`);
        await expect(page.getByRole('heading', { level: 1, name: 'Brand refresh film' })).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`decide-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

const SERVICE = { en: 'Social media design', ar: 'تصميم منشورات التواصل' } as const; // the seed's catalogue

for (const locale of LOCALES) {
  test.describe(`commercial journey (sales rep, Delta Studio) ${locale}`, () => {
    test.use({ storageState: stateOf('sales', locale) });
    const t = (key: string, values?: Record<string, string | number>) => text(locale, key, values);

    test('build and submit a proposal; the client accepts another; it becomes an agreement', async ({
      page,
      browser,
    }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      const data = delta(locale).commercial;
      await prefer(page, locale, 'light');

      // 1. A new proposal from the rep's own open opportunity; the line price comes from the rate card.
      await page.goto(`/opportunities/${data.draft_opportunity}`);
      await page.getByRole('button', { name: t('proposals.new') }).click();
      await expect(page.getByRole('heading', { level: 1, name: 'Atlas social' })).toBeVisible();
      await page.getByRole('button', { name: t('commercial.lines.add') }).click();
      const line = page.getByRole('listitem', { name: t('commercial.lines.line', { n: 1 }) });
      await line.getByLabel(t('commercial.lines.service')).selectOption({ label: SERVICE[locale] });
      await line.getByLabel(t('commercial.lines.quantity')).fill('4');
      const tax = line.getByLabel(t('commercial.lines.tax'));
      await tax.selectOption((await tax.locator('option', { hasText: 'VAT14' }).getAttribute('value')) ?? '');
      // Server preview: 4 x 3,500 = 14,000 + 14% VAT = 15,960.
      await expect(page.getByRole('definition').filter({ hasText: amount(locale, 15_960) })).toBeVisible();
      await page.getByRole('button', { name: t('commercial.lines.save') }).click();
      await page.getByRole('button', { name: t('proposals.submit') }).click();
      // within the discount threshold
      await expect(page.getByText(t('commercial.status.approved'), { exact: true })).toBeVisible();
      // L-8: not accepted yet
      await expect(page.getByRole('button', { name: t('agreements.create.title') })).toHaveCount(0);

      // 2. The client accepts the proposal that was sent to them, through the single-use link (no sign-in).
      const client = await browser.newContext();
      const decision = await client.newPage();
      await prefer(decision, locale, 'light');
      await decision.goto(`/decide/${data.accept_token}`);
      await decision.getByLabel(t('decide.name')).fill('Mona Hassan');
      await decision.getByRole('button', { name: t('decide.accept') }).click();
      await expect(decision.getByRole('heading', { name: t('decide.thanks') })).toBeVisible();
      await decision.goto(`/decide/${data.accept_token}`);
      await expect(decision.getByRole('heading', { name: t('decide.unavailable') })).toBeVisible();
      await client.close();

      // 3. The accepted proposal becomes an agreement, after confirming that the opportunity is won.
      await page.goto('/proposals');
      await page.getByRole('link', { name: /DE-PR-2026-0001/ }).click();
      await expect(page.getByText(t('proposals.acceptedBy', { name: 'Mona Hassan' }))).toBeVisible();
      await page.getByRole('button', { name: t('agreements.create.title') }).click();
      const dialog = page.getByRole('dialog', { name: t('agreements.create.title') });
      await dialog.getByRole('button', { name: t('agreements.create.submit') }).click();
      await expect(dialog.getByRole('alert')).toHaveText(t('agreements.create.confirmRequired'));
      await dialog.getByLabel(t('agreements.create.confirm')).check();
      await dialog.getByRole('button', { name: t('agreements.create.submit') }).click();
      await expect(page.getByRole('heading', { level: 1, name: 'Atlas launch' })).toBeVisible();
      await expect(page.getByText(t('commercial.status.draft'), { exact: true })).toBeVisible();
      await expectAccessible(page);
    });
  });
}
