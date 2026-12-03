/**
 * S1.2: the approvals inbox and the leave page in EN/AR x light/dark x desktop/mobile (axe, baselines), as the
 * Nile Creative Owner (a request from the Design lead waits for them). Then the journey in Delta Studio: the sales
 * rep requests leave (counted days previewed, A-7), their line manager (HR) approves it in the inbox, and the rep
 * sees it approved; the rep never sees their own request in their inbox (SOD-1).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { HR_STATE, LOCALES, OWNER_STATE, SALES_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('approvals inbox', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/approvals');
        await expect(page.getByRole('link', { name: /colleague06@e2e\.test/ })).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`approvals-${locale}-${theme}.png`, { fullPage: true });
      });

      test('leave: who is off', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/leave');
        await expect(page.getByText('colleague06@e2e.test')).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`leave-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

/** The first Sunday at least `weeks` weeks ahead, and the Monday after it (two working days). */
function nextSunday(weeks: number): [string, string] {
  const day = new Date();
  day.setUTCDate(day.getUTCDate() + weeks * 7);
  while (day.getUTCDay() !== 0) day.setUTCDate(day.getUTCDate() + 1);
  const monday = new Date(day);
  monday.setUTCDate(day.getUTCDate() + 1);
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  return [iso(day), iso(monday)];
}

test.describe('leave journey (Delta Studio)', () => {
  test('the rep requests two days, HR approves in the inbox, the rep sees it approved', async ({ browser }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const [sunday, monday] = nextSunday(6 + Math.floor(Math.random() * 40));
    const repContext = await browser.newContext({ storageState: SALES_STATE });
    const rep = await repContext.newPage();
    await prefer(rep, 'en', 'light');
    await rep.goto('/leave');
    await rep.getByRole('button', { name: 'Request leave' }).click();
    const dialog = rep.getByRole('dialog', { name: 'Request leave' });
    await dialog.getByLabel('From').fill(sunday);
    await dialog.getByLabel('To').fill(monday);
    await expect(dialog.getByRole('status')).toContainText('This counts as 2 days.');
    await dialog.getByRole('button', { name: 'Send for approval' }).click();
    const mine = rep.getByRole('region', { name: 'My requests' });
    await expect(mine.getByText('Pending').first()).toBeVisible();
    await rep.goto('/approvals');
    await expect(rep.getByText('Nothing is waiting for you')).toBeVisible(); // never one's own (SOD-1)
    await expectAccessible(rep);

    const hrContext = await browser.newContext({ storageState: HR_STATE });
    const hr = await hrContext.newPage();
    await prefer(hr, 'en', 'light');
    await hr.goto('/approvals');
    const card = hr.getByRole('listitem').filter({ hasText: sunday });
    await card.getByRole('button', { name: 'Approve' }).click();
    await expect(hr.getByText('Nothing is waiting for you')).toBeVisible();
    await hrContext.close();

    await rep.goto('/leave');
    await expect(
      rep.getByRole('region', { name: 'My requests' }).getByRole('listitem').filter({ hasText: 'Approved' }),
    ).not.toHaveCount(0);
    await repContext.close();
  });
});
