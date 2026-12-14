/**
 * S1.6b: the resource schedule. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner:
 * healthy, over-capacity and tentative weeks from 15 Nov 2026.
 *
 * The journey in Delta Studio: the project manager books the sales rep on their project, reaches the week with the
 * keyboard, moves part of it to the next week without dragging. Sales reps, who have no schedule permission, are not offered it.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { delta, LOCALES, OWNER_STATE, stateOf, THEMES } from '../support/seed';
import { digits, pattern, text } from '../support/text';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('schedule', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/schedule');
        await expect(page.getByText('colleague10@e2e.test').filter({ visible: true }).first()).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`schedule-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

for (const locale of LOCALES) {
  test.describe(`schedule: book, split, read (Delta Studio) ${locale}`, () => {
    const t = (key: string, values?: Record<string, string | number>) => text(locale, key, values);

    test('the PM books the rep and splits the work without dragging', async ({ browser }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      const rep = delta(locale).people.sales.email;
      const pmContext = await browser.newContext({ storageState: stateOf('pm', locale) });
      const pm = await pmContext.newPage();
      await prefer(pm, locale, 'light');
      await pm.goto('/schedule');

      await pm.getByRole('button', { name: t('schedule.book'), exact: true }).click();
      const book = pm.getByRole('dialog', { name: t('schedule.bookTitle') });
      await book.getByLabel(t('schedule.who')).selectOption({ label: rep });
      await book.getByLabel(t('schedule.what')).selectOption({ label: 'Delta brand book' });
      await book.getByLabel(t('schedule.hoursPerWeek')).fill('44');
      await expectAccessible(pm);
      await book.getByRole('button', { name: t('schedule.book'), exact: true }).click();
      await expect(book).toBeHidden();

      // Over capacity is said in words, not by colour alone; the cell opens from the keyboard.
      const cells = pm.getByRole('button', { name: pattern(locale, 'schedule.cell', { name: rep }) });
      await expect(cells.first()).toHaveAccessibleName(
        new RegExp(`${digits(locale, '44:00')} / .*${t('schedule.over')}`),
      );
      // the next week is towards the end of the line: left in Arabic
      const [next, back] = locale === 'ar' ? ['ArrowLeft', 'ArrowRight'] : ['ArrowRight', 'ArrowLeft'];
      await cells.first().focus();
      await pm.keyboard.press(next);
      await expect(cells.nth(1)).toBeFocused();
      await pm.keyboard.press(back);
      await pm.keyboard.press('Enter');
      await pm
        .getByRole('dialog')
        .getByRole('button', { name: /Delta brand book/ })
        .click();

      // Move 20 of the 44 hours to the next week.
      const edit = pm.getByRole('dialog', { name: t('schedule.editTitle') });
      const week = await edit.getByLabel(t('schedule.weekOf'), { exact: true }).inputValue();
      const following = new Date(`${week}T00:00:00Z`);
      following.setUTCDate(following.getUTCDate() + 7);
      await edit.getByLabel(t('schedule.weekOf'), { exact: true }).fill(following.toISOString().slice(0, 10));
      await edit.getByLabel(t('schedule.splitHours')).fill('20');
      await edit.getByRole('button', { name: t('schedule.split') }).click();
      await expect(edit).toBeHidden();
      await expect(cells.first()).toHaveAccessibleName(new RegExp(`: ${digits(locale, '24:00')} /`));
      await expect(cells.nth(1)).toHaveAccessibleName(new RegExp(`: ${digits(locale, '20:00')} /`));
      await expectAccessible(pm);
      await pmContext.close();

      // Sales reps have no schedule permission; the menu does not offer it.
      const repContext = await browser.newContext({ storageState: stateOf('sales', locale) });
      const repPage = await repContext.newPage();
      await prefer(repPage, locale, 'light');
      await repPage.goto('/');
      await expect(repPage.getByRole('link', { name: t('shell.nav.time') })).toBeVisible();
      await expect(repPage.getByRole('link', { name: t('shell.nav.schedule') })).toHaveCount(0);
      await repContext.close();
    });
  });
}
