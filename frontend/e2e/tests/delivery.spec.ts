/**
 * S1.5a: projects, the project page and the task board in EN/AR x light/dark x desktop/mobile (axe, baselines), as
 * the Nile Creative Owner (the seeded Ramadan launch for Nile Foods). Then the journey in Delta Studio: the project
 * manager creates a project from the template, is told what is still open when closing it (L-12), and submits a
 * deliverable whose brief is complete (D-7) for internal review, which never lands in their own inbox (D-6).
 * S1.5b: the timeline (with a flagged dependency clash) and the calendar, then the PM reschedules on the timeline
 * with the keyboard (the dates dialog) and by dragging a bar.
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, stateOf, THEMES } from '../support/seed';
import { number, text } from '../support/text';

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

/** The seed's template and deliverable type, as each language names them (devtools e2e_reset `_delivery_setup`). */
const NAMES = {
  en: {
    template: 'Social campaign launch',
    kickoff: 'Kickoff and brief',
    design: 'Design posts',
    caption: 'Caption',
    platform: 'Platform',
  },
  ar: {
    template: 'إطلاق حملة على التواصل الاجتماعي',
    kickoff: 'اجتماع البدء والموجز',
    design: 'تصميم المنشورات',
    caption: 'النص المرافق',
    platform: 'المنصة',
  },
} as const;

for (const locale of LOCALES) {
  test.describe(`delivery journey (Delta Studio) ${locale}`, () => {
    test.use({ storageState: stateOf('pm', locale) });
    const t = (key: string, values?: Record<string, string | number>) => text(locale, key, values);
    const names = NAMES[locale];
    /** "6 Dec – 7 Dec", in the language's digits: the two days, and no other digit between them. */
    const days = (from: number, to: number) =>
      new RegExp(`${number(locale, from)}[^0-9٠-٩]+${number(locale, to)}[^0-9٠-٩]`);

    async function newProject(page: Page, name: string, start?: string) {
      await page.goto('/projects');
      await page.getByRole('button', { name: t('projects.new') }).click();
      const dialog = page.getByRole('dialog', { name: t('projects.new') });
      await dialog.getByLabel(t('projects.name')).fill(name);
      await dialog.getByLabel(t('projects.template')).selectOption({ label: names.template });
      if (start) await dialog.getByLabel(t('projects.start')).fill(start);
      await dialog.getByRole('button', { name: t('projects.create') }).click();
      await expect(page.getByRole('heading', { name })).toBeVisible();
    }

    test('the PM starts a project from the template, cannot close it with open work, and submits a deliverable', async ({
      page,
    }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      await prefer(page, locale, 'light');
      await newProject(page, `Atlas site ${Math.floor(Math.random() * 1_000_000)}`);

      await page.getByRole('button', { name: t('projects.close') }).click();
      // its first clause: "Finish the open work first: 3 open tasks"
      const cannot = t('projects.cannotClose', { tasks: 3, deliverables: 0, milestones: 0 }).split(/[,،]/)[0] ?? '';
      await expect(page.getByRole('alert')).toContainText(cannot);
      await expectAccessible(page);

      await page.getByRole('tab', { name: t('project.tab.deliverables') }).click();
      await page.getByRole('button', { name: t('deliverables.new') }).click();
      const create = page.getByRole('dialog', { name: t('deliverables.new') });
      await create.getByLabel(t('deliverables.titleField')).fill('Launch teaser');
      await create.getByLabel(names.caption).fill('Coming soon.');
      await create.getByLabel(names.platform).selectOption('Instagram');
      await create.getByRole('button', { name: t('deliverables.create') }).click();
      await expect(page.getByRole('heading', { name: 'Launch teaser' })).toBeVisible();

      await page.getByLabel(t('deliverables.link')).fill('https://files.example.test/teaser');
      await page.getByRole('button', { name: t('deliverables.submit') }).click();
      await expect(page.getByText(t('deliverable.status.in_review')).first()).toBeVisible();
      await expect(page.getByText(t('deliverables.decision.pending'))).toBeVisible();
      await expectAccessible(page);

      await page.goto('/approvals');
      await expect(page.getByText(t('approvals.empty.inbox'))).toBeVisible(); // never one's own work (D-6)
    });

    test('the PM reschedules on the timeline with the keyboard and by dragging', async ({ page }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      await prefer(page, locale, 'light');
      await newProject(page, `Nile site ${Math.floor(Math.random() * 1_000_000)}`, '2026-12-06');
      await page.getByRole('tab', { name: t('project.tab.timeline') }).click();

      // The keyboard path (the alternative to dragging): arrows to the dates of "Design posts", Enter, new dates.
      // The dates are the row's second column: towards the end of the line, left in Arabic.
      const grid = page.getByRole('grid');
      await grid.getByRole('gridcell').first().focus();
      await page.keyboard.press('ArrowDown');
      await page.keyboard.press('ArrowDown');
      await page.keyboard.press('ArrowDown');
      await page.keyboard.press(locale === 'ar' ? 'ArrowLeft' : 'ArrowRight');
      const datesOf = (title: string) => t('gantt.dialog.title', { title });
      await expect(page.locator(':focus')).toHaveAccessibleName(new RegExp(datesOf(names.design)));
      await page.keyboard.press('Enter');
      const dates = page.getByRole('dialog', { name: datesOf(names.design) });
      await dates.getByRole('textbox', { name: t('gantt.start'), exact: true }).fill('2026-12-09');
      await dates.getByRole('textbox', { name: t('gantt.end'), exact: true }).fill('2026-12-15');
      await dates.getByRole('button', { name: t('gantt.save') }).click();
      await expect(dates).toBeHidden();
      const design = grid.getByRole('gridcell', { name: new RegExp(datesOf(names.design)) });
      await expect(design).toHaveAccessibleName(days(9, 15));
      await expectAccessible(page);

      // Dragging the first bar (Kickoff and brief) two days later at week zoom (36 px a day): towards the end of the
      // line, which is left in Arabic.
      const before = grid.getByRole('gridcell', { name: new RegExp(datesOf(names.kickoff)) });
      await expect(before).toHaveAccessibleName(days(6, 7));
      const bar = page.locator('svg rect.cursor-grab').first();
      const box = await bar.boundingBox();
      if (!box) throw new Error('no bar');
      const later = locale === 'ar' ? -1 : 1;
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width / 2 + later * 40, box.y + box.height / 2, { steps: 4 });
      await page.mouse.move(box.x + box.width / 2 + later * 72, box.y + box.height / 2, { steps: 4 });
      await page.mouse.up();
      await expect(before).toHaveAccessibleName(days(8, 9));
    });
  });
}
