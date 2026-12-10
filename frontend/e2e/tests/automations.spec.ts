/**
 * S1.11 part 4: the built-in automations (FR-AUT-01; S-74 settings). Screens as Nile Creative's owner, where every
 * automation is on as built: what each watches and who hears it, in EN/AR x light/dark x desktop/mobile (axe). The
 * journey in Lotus Agency: the Owner turns stale deals off, finds it still off after a reload with who turned it off,
 * and turns it on again. The automations themselves run daily on the server (backend/tests/test_automations.py).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, LOTUS_STATE, OWNER_STATE, SEED_DAY_HEADERS, SEED_NOW, THEMES } from '../support/seed';

const atSeedDay = { timezoneId: 'Africa/Cairo', extraHTTPHeaders: SEED_DAY_HEADERS };
const TEXT = {
  en: { title: 'Automations', stale: 'Stale deals', who: 'Who hears it: the project manager.' },
  ar: { title: 'الأتمتة', stale: 'الصفقات الراكدة', who: 'من يُبلَّغ: مدير المشروع.' },
} as const;

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`automations ${locale} ${theme}`, () => {
      test.use({ ...atSeedDay, storageState: OWNER_STATE });

      test('every automation, what it watches and who hears it', async ({ page }) => {
        const text = TEXT[locale];
        await page.clock.setFixedTime(SEED_NOW);
        await prefer(page, locale, theme);
        await page.goto('/settings/automations');
        await expect(page.getByRole('heading', { name: text.title, level: 1 })).toBeVisible();
        await expect(page.getByRole('checkbox')).toHaveCount(6);
        await expect(page.getByLabel(text.stale)).toBeChecked();
        await expect(page.getByText(text.who)).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`automations-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test('the Owner turns an automation off and on again (Lotus Agency)', async ({ browser }, info) => {
  test.skip(info.project.name !== 'desktop', 'one run: it changes data');
  const context = await browser.newContext({ ...atSeedDay, storageState: LOTUS_STATE });
  const page = await context.newPage();
  await page.clock.setFixedTime(SEED_NOW);
  await prefer(page, 'en', 'light');

  await page.goto('/settings/automations');
  await expect(page.getByRole('heading', { name: 'Automations', level: 1 })).toBeVisible();
  const stale = page.getByLabel('Stale deals');
  await expect(stale).toBeChecked();

  await stale.uncheck();
  await expect(page.getByRole('status')).toHaveText('Stale deals is off.');
  await page.reload();
  await expect(page.getByLabel('Stale deals')).not.toBeChecked();
  await expect(page.getByText(/^Turned off by .+ on /)).toBeVisible();
  await expectAccessible(page);

  await page.getByLabel('Stale deals').check();
  await expect(page.getByRole('status')).toHaveText('Stale deals is on.');
  await expect(page.getByLabel('Stale deals')).toBeChecked();
  await context.close();
});
