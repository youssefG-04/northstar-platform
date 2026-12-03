/**
 * S1.6a: time. Baselines in EN/AR x light/dark x desktop/mobile (axe), as the Nile Creative Owner, who approves
 * time: the team's weeks and the designer's submitted week of 15 Nov 2026.
 *
 * The journey in Delta Studio:
 * 1. The project manager logs time for the sales rep on the rep's task (D-8).
 * 2. The rep runs a timer on the task, corrects the day in the week grid and submits the week.
 * 3. The PM approves it from the team's weeks, and the rep's week is then locked (N-3).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, PM_STATE, SALES_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('team weeks', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/time');
        await expect(page.getByRole('link', { name: /colleague10@e2e\.test/ })).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`time-team-${locale}-${theme}.png`, { fullPage: true });
      });

      test('a submitted week', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/time');
        await page.getByRole('link', { name: /colleague10@e2e\.test/ }).click();
        await expect(page.getByRole('heading', { name: /colleague10@e2e\.test/ })).toBeVisible();
        await expect(page.getByText('Design posts').filter({ visible: true }).first()).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`time-week-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('time: log, submit, approve (Delta Studio)', () => {
  test('the PM logs time for the rep, the rep submits the week, the PM approves it', async ({ browser }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');

    // 1. The project manager logs an hour and a half for the rep on the rep's task (D-8).
    const pmContext = await browser.newContext({ storageState: PM_STATE });
    const pm = await pmContext.newPage();
    await prefer(pm, 'en', 'light');
    await pm.goto('/tasks');
    await pm.getByRole('link', { name: 'Write launch captions' }).first().click();
    await pm.getByRole('button', { name: 'Log time' }).click();
    const log = pm.getByRole('dialog', { name: 'Log time' });
    await log.getByLabel('Duration').fill('1:30');
    await log.getByRole('button', { name: 'Save time' }).click();
    await expect(log).toBeHidden();
    const logged = pm.getByRole('region', { name: 'Time' });
    await expect(logged.getByText('sales@e2e.test')).toBeVisible();
    await expect(logged.getByText('1:30').first()).toBeVisible();
    await expectAccessible(pm);

    // 2. The rep runs a timer from their week, which adds its minute (rounded up) to the day.
    const repContext = await browser.newContext({ storageState: SALES_STATE });
    const rep = await repContext.newPage();
    await prefer(rep, 'en', 'light');
    await rep.goto('/time');
    await rep.getByRole('button', { name: 'Start a timer on Write launch captions' }).click();
    await expect(rep.getByText(/Timer running/)).toBeVisible();
    await expectAccessible(rep);
    await rep.getByRole('button', { name: /^Stop/ }).click();
    await expect(rep.getByText(/Timer running/)).toBeHidden();

    // They see the time in their week, correct it to two hours and submit the week.
    // "today" as the browser sees it (the Linux image runs in UTC), the day the PM's dialog proposed
    const today = await rep.evaluate(() =>
      new Date().toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }),
    );
    const cell = rep.getByRole('textbox', { name: `Write launch captions on ${today}` });
    await expect(cell).toHaveValue('1:31');
    await cell.fill('2h');
    await cell.press('Tab');
    await expect(rep.getByRole('cell', { name: '2:00' }).first()).toBeVisible();
    await expect(cell).toHaveValue('2:00');
    await expectAccessible(rep);
    await rep.getByRole('button', { name: 'Submit week' }).click();
    await expect(rep.getByText('Waiting for approval').first()).toBeVisible();
    await expect(cell).toBeDisabled();

    // 3. The PM approves it from the team's weeks; the rep's week is then locked.
    await pm.goto('/time?view=team');
    await pm.getByRole('link', { name: /sales@e2e\.test/ }).click();
    await pm.getByRole('button', { name: 'Approve' }).click();
    await expect(pm.getByText(/Approved time is locked/)).toBeVisible();
    await expectAccessible(pm);

    await rep.reload();
    await expect(rep.getByText(/Approved time is locked/)).toBeVisible();
    await expect(rep.getByRole('button', { name: 'Recall' })).toHaveCount(0);
    await expect(cell).toBeDisabled();
    await pmContext.close();
    await repContext.close();
  });
});
