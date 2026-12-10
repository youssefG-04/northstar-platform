/**
 * S1.12 part 1: Settings, administration (S-75): the subscription. As Nile Creative's owner on the pilot plan, which
 * includes everything: the plan, what it includes, and seats and storage used, in EN/AR x light/dark x
 * desktop/mobile (axe). The figures used are masked in the screenshots: other tests upload files and invite people.
 * Plans narrowed by the operator (AI or the portal left out, seats or storage reached) are covered by
 * backend/tests/test_subscription.py.
 *
 * S1.12 part 2: the organization's export, asked for by Lotus Agency's owner (another organization, so Nile's
 * screenshots never show an export). The password is asked for when the sign-in is not recent (step-up). No worker
 * runs in browser tests, so the export stays waiting; building, the archive and the download link are covered by
 * backend/tests/test_export.py.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, LOTUS_STATE, OWNER_STATE, SEED_DAY_HEADERS, SEED_NOW, THEMES, seed } from '../support/seed';

const atSeedDay = { timezoneId: 'Africa/Cairo', extraHTTPHeaders: SEED_DAY_HEADERS };
const TEXT = {
  en: { title: 'Administration', subscription: 'Subscription', plan: 'Pilot', ai: 'AI assistant: included' },
  ar: {
    title: 'الإدارة',
    subscription: 'الاشتراك',
    plan: 'تجريبية للمرحلة الأولى',
    ai: 'مساعد الذكاء الاصطناعي: مشمول',
  },
} as const;

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`admin ${locale} ${theme}`, () => {
      test.use({ ...atSeedDay, storageState: OWNER_STATE });

      test('the subscription: plan, what it includes, seats and storage', async ({ page }) => {
        const text = TEXT[locale];
        await page.clock.setFixedTime(SEED_NOW);
        await prefer(page, locale, theme);
        await page.goto('/settings/admin');
        await expect(page.getByRole('heading', { name: text.title, level: 1 })).toBeVisible();
        await expect(page.getByRole('heading', { name: text.subscription })).toBeVisible();
        await expect(page.getByText(new RegExp(`^${text.plan} · `))).toBeVisible();
        await expect(page.getByText(text.ai)).toBeVisible();
        await expect(page.locator('meter')).toHaveCount(2);
        if (locale === 'en') {
          await expect(page.getByText(/^\d+ of 25$/)).toBeVisible(); // seats
          await expect(page.getByText(/^[\d.]+ GB of 50 GB$/)).toBeVisible(); // storage
        }
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`admin-${locale}-${theme}.png`, {
          fullPage: true,
          mask: [page.locator('dd .ns-tabular'), page.locator('meter')],
        });
      });
    });
  }
}

test.describe('organization export', () => {
  test.use({ storageState: LOTUS_STATE });

  test('the owner prepares an export, confirming the password when asked', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/settings/admin');
    const section = page.getByRole('region', { name: "Export the organization's data" });
    const prepare = section.getByRole('button', { name: 'Prepare an export' });
    const waiting = section.getByText(/^(Waiting|Being prepared)$/).first();
    // The first project asks; the second finds that export still waiting (one at a time), with the button disabled.
    await expect(section.getByText('No export yet.').or(waiting)).toBeVisible();
    if (await prepare.isEnabled()) {
      await prepare.click();
      const dialog = page.getByRole('dialog', { name: 'Confirm it is you' });
      await expect(dialog.or(waiting)).toBeVisible();
      if (await dialog.isVisible()) {
        await dialog.getByLabel('Password').fill(seed().password);
        await dialog.getByRole('button', { name: 'Confirm' }).click();
      }
    }
    await expect(waiting).toBeVisible();
    await expect(section.getByRole('status')).toHaveText('Preparing the export. This page updates when it is ready.');
    await expect(prepare).toBeDisabled();
    await expectAccessible(page);
  });
});
