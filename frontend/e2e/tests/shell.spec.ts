/**
 * S0.5 exit criterion: the shell passes axe in EN/AR x light/dark x desktop/mobile (projects), and visual baselines
 * exist for each page template in every combination (DESIGN_SYSTEM §12.6).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, SEED_DAY_HEADERS, SEED_NOW, THEMES } from '../support/seed';

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test('sign-in page', async ({ page }) => {
        await prefer(page, locale, theme);
        await page.goto('/account/login');
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`login-${locale}-${theme}.png`, { fullPage: true });
      });

      test.describe('signed in', () => {
        // The home's figures are the seed's: the server and the browser both see the seed's day (devtools FixedNow).
        test.use({ storageState: OWNER_STATE, timezoneId: 'Africa/Cairo', extraHTTPHeaders: SEED_DAY_HEADERS });

        test('home in the shell', async ({ page }) => {
          await page.clock.setFixedTime(SEED_NOW);
          await prefer(page, locale, theme);
          await page.goto('/');
          await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
          await expectDirection(page, locale);
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`home-${locale}-${theme}.png`, { fullPage: true });
        });

        test('members grid', async ({ page }) => {
          await prefer(page, locale, theme);
          await page.goto('/settings/members');
          const grid = page.getByRole('grid');
          await expect(grid).toBeVisible();
          await expect(grid.getByRole('row')).toHaveCount(17); // header + 16 members of Nile Creative
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`members-${locale}-${theme}.png`, { fullPage: true });
        });
      });
    });
  }
}

test.describe('shell behaviour', () => {
  test.use({ storageState: OWNER_STATE });

  test('numbers line up in tables in both digit systems (ADR-0024: tabular figures)', async ({ page }) => {
    await prefer(page, 'ar', 'light');
    await page.goto('/');
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    const widths = await page.evaluate(async () => {
      const cell = (text: string) => {
        const span = document.createElement('span');
        span.className = 'ns-tabular';
        span.style.font = 'inherit';
        span.textContent = text;
        document.querySelector('main')?.append(span);
        return span;
      };
      const samples = ['١١١٬١١١٫١١', '٨٨٨٬٨٨٨٫٨٨', '111,111.11', '888,888.88'].map(cell);
      await document.fonts.ready;
      return samples.map((s) => Math.round(s.getBoundingClientRect().width * 10) / 10);
    });
    expect(widths[0]).toBe(widths[1]); // Arabic-Indic digits
    expect(widths[2]).toBe(widths[3]); // Western digits
  });

  test('the sidebar sits at the logical start and the skip link reaches main', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'the sidebar is a drawer on mobile');
    for (const locale of LOCALES) {
      await prefer(page, locale, 'light');
      await page.goto('/');
      const nav = await page.getByRole('navigation').first().boundingBox();
      const main = await page.locator('main').boundingBox();
      expect(nav && main && (locale === 'ar' ? nav.x > main.x : nav.x < main.x)).toBe(true);
    }
    await page.keyboard.press('Tab');
    await expect(page.getByRole('link', { name: /skip|انتقل/i })).toBeFocused();
  });

  test('on mobile the navigation opens as a drawer', async ({ page }, info) => {
    test.skip(info.project.name !== 'mobile', 'mobile only');
    await prefer(page, 'en', 'light');
    await page.goto('/');
    await page.getByRole('button', { name: 'Open menu' }).click();
    await page.getByRole('dialog').getByRole('link', { name: 'Members' }).click();
    await expect(page.getByRole('heading', { name: 'Members', level: 1 })).toBeVisible();
  });
});
