/**
 * S1.12 part 4: the setup wizard (S-02; workflow 2.5, journey J1).
 * - Papyrus Studio, just created and only looked at: the wizard's first step and the template pack's preview, in
 *   EN/AR x light/dark x desktop/mobile (axe), and the home page's way back to the setup.
 * - Scarab Media, just created: its Owner skips the legal entity, applies the social and performance pack, skips the
 *   other steps and finishes. The second project finds the setup finished.
 * Copying a pack, reusing records already there, the steps found done and who may onboard are covered by
 * backend/tests/test_onboarding.py.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, PAPYRUS_STATE, SCARAB_STATE, THEMES } from '../support/seed';

const TEXT = {
  en: {
    title: 'Set up your agency',
    entity: 'Step 1 of 6: Legal entity',
    steps: 'Setup steps',
    packStep: /Template pack/,
    pack: 'Step 2 of 6: Template pack',
    preview: 'What Social and performance agency adds',
    service: 'Social Media Management',
  },
  ar: {
    title: 'إعداد وكالتك',
    entity: 'الخطوة ١ من ٦: الكيان القانوني',
    steps: 'خطوات الإعداد',
    packStep: /حزمة القوالب/,
    pack: 'الخطوة ٢ من ٦: حزمة القوالب',
    preview: 'ما تضيفه وكالة تواصل اجتماعي وأداء',
    service: 'إدارة وسائل التواصل الاجتماعي',
  },
} as const;

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`onboarding ${locale} ${theme}`, () => {
      test.use({ storageState: PAPYRUS_STATE });

      test('the first step and the template packs of a new organization', async ({ page }) => {
        const text = TEXT[locale];
        await prefer(page, locale, theme);
        await page.goto('/onboarding');
        await expect(page.getByRole('heading', { name: text.title, level: 1 })).toBeVisible();
        await expect(page.getByRole('heading', { name: text.entity, level: 2 })).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`onboarding-${locale}-${theme}.png`, { fullPage: true });

        await page.getByRole('navigation', { name: text.steps }).getByRole('button', { name: text.packStep }).click();
        await expect(page.getByRole('heading', { name: text.pack, level: 2 })).toBeVisible();
        await expect(page.getByRole('region', { name: text.preview }).getByText(text.service)).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`onboarding-pack-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('setup from the home page', () => {
  test.use({ storageState: PAPYRUS_STATE });

  test('the home page leads back to an unfinished setup', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/');
    const card = page.getByRole('region', { name: 'Finish setting up your agency' });
    await expect(card.getByText('0 of 5 steps done or skipped')).toBeVisible();
    await card.getByRole('link', { name: 'Continue setup' }).click();
    await expect(page).toHaveURL(/\/onboarding$/);
    await expect(page.getByRole('heading', { name: 'Set up your agency', level: 1 })).toBeVisible();
  });
});

test.describe('setup wizard', () => {
  test.use({ storageState: SCARAB_STATE });

  test('the owner applies a pack, skips the other steps and finishes', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/onboarding');
    const step = (name: string) => page.getByRole('heading', { name, level: 2 });
    const finished = page.getByText(/^Setup was finished on /);
    // The first project goes through the wizard; the second finds the setup it finished.
    await expect(step('Step 1 of 6: Legal entity').or(finished)).toBeVisible();
    if (!(await finished.isVisible())) {
      await page.getByRole('button', { name: 'Skip for now' }).click();
      await expect(step('Step 2 of 6: Template pack')).toBeVisible();
      await page.getByRole('radio', { name: /^Social and performance agency/ }).check();
      const preview = page.getByRole('region', { name: 'What Social and performance agency adds' });
      await expect(preview.getByText('Paid Advertising')).toBeVisible();
      await page.getByRole('button', { name: 'Apply this pack' }).click();
      for (const next of [
        'Step 3 of 6: Import clients',
        'Step 4 of 6: Invite your team',
        'Step 5 of 6: Integrations',
      ]) {
        await expect(step(next)).toBeVisible();
        await page.getByRole('button', { name: 'Skip for now' }).click();
      }
      await expect(step('Step 6 of 6: Review and finish')).toBeVisible();
      await expect(page.getByText('Every step is done or skipped.')).toBeVisible();
      await page.getByRole('button', { name: 'Finish setup' }).click();
      await expect(finished).toBeVisible();
    }
    await expect(page.getByRole('region', { name: 'Your first results' })).toBeVisible();
    await expectAccessible(page);

    await page
      .getByRole('navigation', { name: 'Setup steps' })
      .getByRole('button', { name: /Template pack/ })
      .click();
    await expect(page.getByText(/^Social and performance agency was applied on /)).toBeVisible();
    await expect(page.getByText('3 services added')).toBeVisible();
    await expect(page.getByText('3 project templates added')).toBeVisible();

    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Finish setting up your agency' })).toHaveCount(0);
  });
});
