/**
 * S1.4: proposals and the client decision page in EN/AR x light/dark x desktop/mobile (axe, baselines), then the
 * journey in Delta Studio: the sales rep builds and submits a proposal (server totals), the client accepts another one
 * through the single-use link (L-8), and the accepted proposal becomes an agreement (L-9, confirmation).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, SALES_STATE, seed, THEMES } from '../support/seed';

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

test.describe('commercial journey (sales rep, Delta Studio)', () => {
  test.use({ storageState: SALES_STATE });

  test('build and submit a proposal; the client accepts another; it becomes an agreement', async ({
    page,
    browser,
  }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const data = seed();
    await prefer(page, 'en', 'light');

    // 1. A new proposal from the rep's own open opportunity; the line price comes from the rate card.
    await page.goto(`/opportunities/${data.commercial.draft_opportunity}`);
    await page.getByRole('button', { name: 'New proposal' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Atlas social' })).toBeVisible();
    await page.getByRole('button', { name: 'Add line' }).click();
    const line = page.getByRole('listitem', { name: 'Line 1' });
    await line.getByLabel('Service').selectOption({ label: 'Social media design' });
    await line.getByLabel('Quantity').fill('4');
    await line.getByLabel('Tax').selectOption({ label: 'VAT14 (14%)' });
    // Server preview: 4 x 3,500 = 14,000 + 14% VAT = 15,960.
    await expect(page.getByRole('definition').filter({ hasText: '15,960.00' })).toBeVisible();
    await page.getByRole('button', { name: 'Save lines' }).click();
    await page.getByRole('button', { name: 'Submit' }).click();
    await expect(page.getByText('Approved', { exact: true })).toBeVisible(); // within the discount threshold
    await expect(page.getByRole('button', { name: 'Create agreement' })).toHaveCount(0); // L-8: not accepted yet

    // 2. The client accepts the proposal that was sent to them, through the single-use link (no sign-in).
    const client = await browser.newContext();
    const decision = await client.newPage();
    await decision.goto(`/decide/${data.commercial.accept_token}`);
    await decision.getByLabel('Your full name').fill('Mona Hassan');
    await decision.getByRole('button', { name: 'Accept' }).click();
    await expect(decision.getByRole('heading', { name: 'Thank you' })).toBeVisible();
    await decision.goto(`/decide/${data.commercial.accept_token}`);
    await expect(decision.getByRole('heading', { name: 'This link is no longer available' })).toBeVisible();
    await client.close();

    // 3. The accepted proposal becomes an agreement, after confirming that the opportunity is won.
    await page.goto('/proposals');
    await page.getByRole('link', { name: /DE-PR-2026-0001/ }).click();
    await expect(page.getByText('Accepted by Mona Hassan.')).toBeVisible();
    await page.getByRole('button', { name: 'Create agreement' }).click();
    const dialog = page.getByRole('dialog', { name: 'Create agreement' });
    await dialog.getByRole('button', { name: 'Create agreement' }).click();
    await expect(dialog.getByRole('alert')).toHaveText('Confirm to continue.');
    await dialog.getByLabel(/marks the opportunity as won/).check();
    await dialog.getByRole('button', { name: 'Create agreement' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Atlas launch' })).toBeVisible();
    await expect(page.getByText('Draft', { exact: true })).toBeVisible();
    await expectAccessible(page);
  });
});
