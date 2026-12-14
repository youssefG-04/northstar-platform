/**
 * S1.3: the pipeline board and leads in EN/AR x light/dark x desktop/mobile (axe, baselines), then the journeys as
 * the Delta Studio sales rep: a lead converted into an opportunity, a keyboard-only stage move (WCAG 2.5.7), and a
 * guarded close (L-4).
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, stateOf, THEMES } from '../support/seed';
import { text } from '../support/text';

const FIXED = new Date('2026-11-20T10:00:00Z');

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('pipeline board', async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
        await page.goto('/pipeline');
        const board = page.getByRole('region', { name: locale === 'ar' ? 'مسار المبيعات' : 'Pipeline' });
        await expect(
          board.getByRole('link', { name: locale === 'ar' ? 'Ramadan campaign' : 'Ramadan campaign' }),
        ).toBeVisible();
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`pipeline-${locale}-${theme}.png`, { fullPage: true });
      });

      test('leads list', async ({ page }) => {
        await prefer(page, locale, theme);
        await page.goto('/leads');
        await expect(page.getByRole('grid').getByRole('row')).toHaveCount(4); // header + 3 seeded leads
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`leads-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('pipeline: reading', () => {
  test.use({ storageState: OWNER_STATE });

  test('a client shows its opportunities and activity', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    await page.getByRole('link', { name: /Nile Foods/ }).click();
    await expect(page.getByRole('heading', { name: 'Opportunities' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Ramadan campaign' })).toBeVisible();
    await expect(page.getByText('Kick-off call')).toBeVisible();
    await expectAccessible(page);
  });
});

/** The default pipeline's stages the journey uses, as each language names them (crm/application/settings.py). */
const STAGES = {
  en: { qualification: 'Qualification', discovery: 'Discovery', lost: 'Lost' },
  ar: { qualification: 'التأهيل', discovery: 'الاستكشاف', lost: 'خاسرة' },
} as const;

for (const locale of LOCALES) {
  test.describe(`pipeline: selling (sales rep, Delta Studio) ${locale}`, () => {
    test.use({ storageState: stateOf('sales', locale) });
    const t = (key: string, values?: Record<string, string | number>) => text(locale, key, values);
    const stage = STAGES[locale];
    const board = (page: Page) => page.getByRole('region', { name: t('pipeline.title') });
    const card = (page: Page, name: string) => board(page).getByRole('listitem').filter({ hasText: name });

    test('convert a lead, move the deal with the keyboard, then close it as lost with a reason', async ({
      page,
    }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      const id = Math.random().toString(36).slice(2, 7);
      const deal = `Atlas rebrand ${id}`;
      await prefer(page, locale, 'light');
      await page.goto('/leads');
      await page.getByRole('button', { name: t('lead.new') }).click();
      const dialog = page.getByRole('dialog', { name: t('lead.new') });
      await dialog.getByRole('textbox', { name: t('lead.field.name'), exact: true }).fill(deal);
      await dialog.getByLabel(t('lead.field.company')).fill(`Atlas ${id}`);
      await dialog.getByLabel(t('lead.field.value')).fill('25000');
      await dialog.getByRole('button', { name: t('client.save') }).click();
      await expect(page.getByRole('heading', { level: 1, name: deal })).toBeVisible();

      await page.getByRole('button', { name: t('lead.convert.action') }).click();
      const convert = page.getByRole('dialog', { name: t('lead.convert.title') });
      await expect(convert.getByText(t('lead.convert.newCompany', { name: `Atlas ${id}` }))).toBeVisible();
      await convert.getByRole('button', { name: t('lead.convert.confirm') }).click();
      await expect(page.getByRole('heading', { level: 1, name: deal })).toBeVisible(); // the opportunity page

      await page.goto('/pipeline');
      const first = card(page, deal);
      await expect(first).toBeVisible();
      // Keyboard only (WCAG 2.5.7): Space to pick up, the arrow towards the next stage (Left in Arabic), Space to drop.
      await first.getByRole('button', { name: t('board.handle', { title: deal }), exact: true }).focus();
      await page.keyboard.press('Space');
      // Announced to screen readers: picked up, then where the card is.
      const over = (column: string) => page.getByText(t('board.announce.over', { title: deal, column }));
      await expect(over(stage.qualification)).toBeAttached();
      // dnd-kit starts listening for arrow keys on a timer after the pick-up, so under load a key pressed the instant
      // the announcement appears can arrive first and be ignored. Press again only if the card has visibly not moved.
      const next = locale === 'ar' ? 'ArrowLeft' : 'ArrowRight';
      await expect(async () => {
        if (await over(stage.qualification).count()) await page.keyboard.press(next);
        await expect(over(stage.discovery)).toBeAttached({ timeout: 1000 });
      }).toPass({ timeout: 8000 });
      await page.keyboard.press('Space');
      const discovery = board(page).getByRole('region', { name: stage.discovery });
      await expect(discovery.getByRole('link', { name: deal })).toBeVisible();

      await card(page, deal)
        .getByRole('button', { name: t('board.moveTo', { title: deal }) })
        .click();
      await page.getByRole('menuitem', { name: stage.lost }).click();
      const close = page.getByRole('dialog', { name: t('pipeline.close.lostTitle') });
      // L-4: a reason is required
      await expect(close.getByRole('button', { name: t('pipeline.close.confirmLost') })).toBeDisabled();
      await close.getByLabel(t('pipeline.close.reason')).fill('Chose an in-house team');
      await close.getByRole('button', { name: t('pipeline.close.confirmLost') }).click();
      const lost = board(page).getByRole('region', { name: stage.lost });
      await expect(lost.getByRole('link', { name: deal })).toBeVisible();
      await expectAccessible(page);
    });
  });
}
