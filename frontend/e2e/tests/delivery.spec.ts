/**
 * S1.5a: projects, the project page and the task board in EN/AR x light/dark x desktop/mobile (axe, baselines), as
 * the Nile Creative Owner (the seeded Ramadan launch for Nile Foods). Then the journey in Delta Studio: the project
 * manager creates a project from the template, is told what is still open when closing it (L-12), and submits a
 * deliverable whose brief is complete (D-7) for internal review, which never lands in their own inbox (D-6).
 * S1.5b: the timeline (with a flagged dependency clash) and the calendar, then the PM reschedules on the timeline
 * with the keyboard (the dates dialog) and by dragging a bar.
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, PM_STATE, THEMES } from '../support/seed';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('projects', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/projects');
        await expect(page.getByText('Ramadan launch')).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`projects-${locale}-${theme}.png`, { fullPage: true });
      });

      test('project page', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/projects');
        await page.getByRole('link', { name: 'PJ-2026-0001' }).click();
        await expect(page.getByRole('heading', { name: 'Ramadan launch' })).toBeVisible();
        await expect(page.getByText('Late product photos from the client')).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`project-${locale}-${theme}.png`, { fullPage: true });
      });

      test('project timeline', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/projects');
        await page.getByRole('link', { name: 'PJ-2026-0001' }).click();
        await page.getByRole('tab', { name: locale === 'ar' ? 'الجدول الزمني' : 'Timeline' }).click();
        await expect(page.getByRole('grid')).toBeVisible();
        // the video starts before the posts are done: flagged in words, never moved (D-4)
        await expect(
          page.getByText(locale === 'ar' ? 'تبدأ قبل انتهاء Design posts' : 'Starts before Design posts ends'),
        ).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`timeline-${locale}-${theme}.png`, { fullPage: true });
      });

      test('calendar', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/calendar');
        await expect(
          page.getByRole('heading', { level: 2, name: locale === 'ar' ? /نوفمبر/ : /November 2026/ }),
        ).toBeVisible();
        await expect(page.getByRole('link', { name: /Design posts/ })).toBeVisible();
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`calendar-${locale}-${theme}.png`, { fullPage: true });
      });

      test('task board', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/tasks');
        await page.getByRole('tab', { name: locale === 'ar' ? 'لوحة' : 'Board' }).click();
        await expect(page.getByRole('link', { name: 'Design posts' })).toBeVisible(); // task titles are data
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`tasks-board-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('delivery journey (Delta Studio)', () => {
  test.use({ storageState: PM_STATE });

  test('the PM starts a project from the template, cannot close it with open work, and submits a deliverable', async ({
    page,
  }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const name = `Atlas site ${Math.floor(Math.random() * 1_000_000)}`;
    await prefer(page, 'en', 'light');
    await page.goto('/projects');
    await page.getByRole('button', { name: 'New project' }).click();
    const dialog = page.getByRole('dialog', { name: 'New project' });
    await dialog.getByLabel('Project name').fill(name);
    await dialog.getByLabel('Template').selectOption({ label: 'Social campaign launch' });
    await dialog.getByRole('button', { name: 'Create project' }).click();
    await expect(page.getByRole('heading', { name })).toBeVisible();

    await page.getByRole('button', { name: 'Close project' }).click();
    await expect(page.getByRole('alert')).toContainText('Finish the open work first: 3 open tasks');
    await expectAccessible(page);

    await page.getByRole('tab', { name: 'Deliverables' }).click();
    await page.getByRole('button', { name: 'New deliverable' }).click();
    const create = page.getByRole('dialog', { name: 'New deliverable' });
    await create.getByLabel('Title').fill('Launch teaser');
    await create.getByLabel('Caption').fill('Coming soon.');
    await create.getByLabel('Platform').selectOption('Instagram');
    await create.getByRole('button', { name: 'Create deliverable' }).click();
    await expect(page.getByRole('heading', { name: 'Launch teaser' })).toBeVisible();

    await page.getByLabel('Link to the work').fill('https://files.example.test/teaser');
    await page.getByRole('button', { name: 'Submit for review' }).click();
    await expect(page.getByText('In review').first()).toBeVisible();
    await expect(page.getByText('Waiting for review')).toBeVisible();
    await expectAccessible(page);

    await page.goto('/approvals');
    await expect(page.getByText('Nothing is waiting for you')).toBeVisible(); // never one's own work (D-6)
  });

  test('the PM reschedules on the timeline with the keyboard and by dragging', async ({ page }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const name = `Nile site ${Math.floor(Math.random() * 1_000_000)}`;
    await prefer(page, 'en', 'light');
    await page.goto('/projects');
    await page.getByRole('button', { name: 'New project' }).click();
    const dialog = page.getByRole('dialog', { name: 'New project' });
    await dialog.getByLabel('Project name').fill(name);
    await dialog.getByLabel('Template').selectOption({ label: 'Social campaign launch' });
    await dialog.getByLabel('Start date').fill('2026-12-06');
    await dialog.getByRole('button', { name: 'Create project' }).click();
    await expect(page.getByRole('heading', { name })).toBeVisible();
    await page.getByRole('tab', { name: 'Timeline' }).click();

    // The keyboard path (the alternative to dragging): arrows to the dates of "Design posts", Enter, new dates.
    const grid = page.getByRole('grid');
    await grid.getByRole('gridcell').first().focus();
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowDown');
    await page.keyboard.press('ArrowRight');
    await expect(page.locator(':focus')).toHaveAccessibleName(/Dates of Design posts/);
    await page.keyboard.press('Enter');
    const dates = page.getByRole('dialog', { name: 'Dates of Design posts' });
    await dates.getByRole('textbox', { name: 'Start', exact: true }).fill('2026-12-09');
    await dates.getByRole('textbox', { name: 'End', exact: true }).fill('2026-12-15');
    await dates.getByRole('button', { name: 'Save dates' }).click();
    await expect(dates).toBeHidden();
    await expect(grid.getByRole('gridcell', { name: /Dates of Design posts: 9 Dec – 15 Dec/ })).toBeVisible();
    await expectAccessible(page);

    // Dragging the first bar (Kickoff and brief) two days later at week zoom (36 px a day).
    const before = grid.getByRole('gridcell', { name: /Dates of Kickoff and brief/ });
    await expect(before).toHaveAccessibleName(/6 Dec – 7 Dec/);
    const bar = page.locator('svg rect.cursor-grab').first();
    const box = await bar.boundingBox();
    if (!box) throw new Error('no bar');
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width / 2 + 40, box.y + box.height / 2, { steps: 4 });
    await page.mouse.move(box.x + box.width / 2 + 72, box.y + box.height / 2, { steps: 4 });
    await page.mouse.up();
    await expect(before).toHaveAccessibleName(/8 Dec – 9 Dec/);
  });
});
