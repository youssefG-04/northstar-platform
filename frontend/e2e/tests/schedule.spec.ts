/**
 * S1.6b: the resource schedule. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner:
 * healthy, over-capacity and tentative weeks from 15 Nov 2026.
 *
 * The journey in Delta Studio: the project manager books the sales rep on their project, reaches the week with the
 * keyboard, moves part of it to the next week without dragging. Sales reps, who have no schedule permission, are not offered it.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, PM_STATE, SALES_STATE, THEMES } from '../support/seed';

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

test.describe('schedule: book, split, read (Delta Studio)', () => {
  test('the PM books the rep and splits the work without dragging', async ({ browser }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const pmContext = await browser.newContext({ storageState: PM_STATE });
    const pm = await pmContext.newPage();
    await prefer(pm, 'en', 'light');
    await pm.goto('/schedule');

    await pm.getByRole('button', { name: 'Book', exact: true }).click();
    const book = pm.getByRole('dialog', { name: 'Book work' });
    await book.getByLabel('Person or role').selectOption({ label: 'sales@e2e.test' });
    await book.getByLabel('Project or deal').selectOption({ label: 'Delta brand book' });
    await book.getByLabel('Hours per week').fill('44');
    await expectAccessible(pm);
    await book.getByRole('button', { name: 'Book', exact: true }).click();
    await expect(book).toBeHidden();

    // Over capacity is said in words, not by colour alone; the cell opens from the keyboard.
    const cells = pm.getByRole('button', { name: /^sales@e2e\.test, week of/ });
    await expect(cells.first()).toHaveAccessibleName(/44:00 \/ .*Over capacity/);
    await cells.first().focus();
    await pm.keyboard.press('ArrowRight');
    await expect(cells.nth(1)).toBeFocused();
    await pm.keyboard.press('ArrowLeft');
    await pm.keyboard.press('Enter');
    await pm
      .getByRole('dialog')
      .getByRole('button', { name: /Delta brand book/ })
      .click();

    // Move 20 of the 44 hours to the next week.
    const edit = pm.getByRole('dialog', { name: 'Change booking' });
    const week = await edit.getByLabel('Week of').inputValue();
    const next = new Date(`${week}T00:00:00Z`);
    next.setUTCDate(next.getUTCDate() + 7);
    await edit.getByLabel('Week of').fill(next.toISOString().slice(0, 10));
    await edit.getByLabel('Hours to move').fill('20');
    await edit.getByRole('button', { name: 'Split' }).click();
    await expect(edit).toBeHidden();
    await expect(cells.first()).toHaveAccessibleName(/: 24:00 \//);
    await expect(cells.nth(1)).toHaveAccessibleName(/: 20:00 \//);
    await expectAccessible(pm);
    await pmContext.close();

    // Sales reps have no schedule permission; the menu does not offer it.
    const repContext = await browser.newContext({ storageState: SALES_STATE });
    const rep = await repContext.newPage();
    await prefer(rep, 'en', 'light');
    await rep.goto('/');
    await expect(rep.getByRole('link', { name: 'Time' })).toBeVisible();
    await expect(rep.getByRole('link', { name: 'Schedule' })).toHaveCount(0);
    await repContext.close();
  });
});
