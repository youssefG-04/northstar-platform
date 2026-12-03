/**
 * S1.1: the people directory, a profile and the organization structure in EN/AR x light/dark x desktop/mobile
 * (axe, baselines), as the Nile Creative Owner, who reads every profile but holds no personal-data class: personal
 * fields never appear (ST-AUTHZ-05). Then the journeys in Delta Studio: HR records an identity number that the
 * person themself does not see; the admin changes the calendar and the structure beyond sales.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { ADMIN_STATE, HR_STATE, LOCALES, OWNER_STATE, seed, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('people directory', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/people');
        await expect(page.getByRole('grid').getByRole('link', { name: /colleague10@e2e\.test/ })).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`people-${locale}-${theme}.png`, { fullPage: true });
      });

      test('a profile without personal data for a reader without PERS', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto(`/people/${seed().people.nile_designer}`);
        await expect(page.getByText(locale === 'ar' ? 'الرسم التوضيحي' : 'Illustration')).toBeVisible();
        await expect(
          page.getByRole('heading', { name: locale === 'ar' ? 'البيانات الشخصية' : 'Personal data' }),
        ).toHaveCount(0);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`person-${locale}-${theme}.png`, { fullPage: true });
      });

      test('organization structure', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/settings/structure');
        await expect(page.getByText(locale === 'ar' ? 'الإبداع' : 'Creative', { exact: true })).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`structure-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('people: personal data (Delta Studio)', () => {
  test('HR records a national ID; a reader without PERS does not see it', async ({ browser }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const data = seed();
    const hrContext = await browser.newContext({ storageState: HR_STATE });
    const hr = await hrContext.newPage();
    await prefer(hr, 'en', 'light');
    await hr.goto(`/people/${data.people.delta_rep}`);
    await hr.getByRole('region', { name: 'Personal data' }).getByRole('button', { name: 'Edit' }).click();
    const dialog = hr.getByRole('dialog', { name: 'Edit personal data' });
    await dialog.getByLabel('National ID').fill('29001010101234');
    await dialog.getByRole('button', { name: 'Save' }).click();
    await expect(hr.getByRole('region', { name: 'Personal data' }).getByText('29001010101234')).toBeVisible();
    await expectAccessible(hr);
    await hrContext.close();

    // The Delta admin reads every profile but holds no personal-data class (ST-AUTHZ-05).
    const adminContext = await browser.newContext({ storageState: ADMIN_STATE });
    const admin = await adminContext.newPage();
    await prefer(admin, 'en', 'light');
    await admin.goto(`/people/${data.people.delta_rep}`);
    await expect(admin.getByRole('heading', { name: 'Work' })).toBeVisible();
    await expect(admin.getByRole('heading', { name: 'Personal data' })).toHaveCount(0);
    await expect(admin.getByText('29001010101234')).toHaveCount(0);
    await adminContext.close();
  });
});

test.describe('people: calendar and structure (Delta Studio admin)', () => {
  test.use({ storageState: ADMIN_STATE });

  test('add and remove a future work week; add a department beyond sales', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const id = Math.random().toString(36).slice(2, 7);
    await prefer(page, 'en', 'light');
    await page.goto('/settings/calendar');
    await page
      .getByLabel('Starts on (a future date)')
      .fill(`2031-0${1 + Math.floor(Math.random() * 9)}-1${Math.floor(Math.random() * 9)}`);
    await page.getByLabel('Hours a day').fill('7');
    await page.getByLabel('Friday').check();
    await page.getByRole('button', { name: 'Add work week' }).click();
    const added = page
      .getByRole('region', { name: 'Work weeks' })
      .getByRole('listitem')
      .filter({ hasText: '7 h a day' });
    await expect(added).toHaveCount(1);
    await added.getByRole('button', { name: 'Remove' }).click();
    await expect(added).toHaveCount(0);
    const today = page.getByRole('region', { name: 'Work weeks' }).getByRole('listitem').first();
    await expect(today.getByRole('button', { name: 'Remove' })).toHaveCount(0); // in force: never removed (N-21)
    await expectAccessible(page);

    await page.goto('/settings/structure');
    await page.getByRole('button', { name: 'Add department' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Name in English').fill(`Design ${id}`);
    await dialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByText(`Design ${id}`)).toBeVisible();
  });
});
