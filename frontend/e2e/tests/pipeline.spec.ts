/**
 * S1.3: the pipeline board and leads in EN/AR x light/dark x desktop/mobile (axe, baselines), then the journeys as
 * the Delta Studio sales rep: a lead converted into an opportunity, a keyboard-only stage move (WCAG 2.5.7), and a
 * guarded close (L-4).
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, SALES_STATE, THEMES } from '../support/seed';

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

test.describe('pipeline: selling (sales rep, Delta Studio)', () => {
  test.use({ storageState: SALES_STATE });

  async function card(page: Page, name: string) {
    return page.getByRole('region', { name: 'Pipeline' }).getByRole('listitem').filter({ hasText: name });
  }

  test('convert a lead, move the deal with the keyboard, then close it as lost with a reason', async ({
    page,
  }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const id = Math.random().toString(36).slice(2, 7);
    const deal = `Atlas rebrand ${id}`;
    await prefer(page, 'en', 'light');
    await page.goto('/leads');
    await page.getByRole('button', { name: 'New lead' }).click();
    const dialog = page.getByRole('dialog', { name: 'New lead' });
    await dialog.getByRole('textbox', { name: 'Lead', exact: true }).fill(deal);
    await dialog.getByLabel('Company').fill(`Atlas ${id}`);
    await dialog.getByLabel('Expected value').fill('25000');
    await dialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(page.getByRole('heading', { level: 1, name: deal })).toBeVisible();

    await page.getByRole('button', { name: 'Convert' }).click();
    const convert = page.getByRole('dialog', { name: 'Convert this lead' });
    await expect(convert.getByText(`Create the client Atlas ${id}`)).toBeVisible();
    await convert.getByRole('button', { name: 'Confirm conversion' }).click();
    await expect(page.getByRole('heading', { level: 1, name: deal })).toBeVisible(); // the opportunity page

    await page.goto('/pipeline');
    const first = await card(page, deal);
    await expect(first).toBeVisible();
    // Keyboard only (WCAG 2.5.7): Space to pick up, Right arrow to the next stage (Left in Arabic), Space to drop.
    await first.getByRole('button', { name: `Move ${deal}`, exact: true }).focus();
    await page.keyboard.press('Space');
    // Announced to screen readers: picked up, then where the card is.
    await expect(page.getByText(`${deal} is over Qualification.`)).toBeAttached();
    // dnd-kit starts listening for arrow keys on a timer after the pick-up, so under load a key pressed the instant
    // the announcement appears can arrive first and be ignored. Press again only if the card has visibly not moved.
    const overDiscovery = page.getByText(`${deal} is over Discovery.`);
    await expect(async () => {
      if (await page.getByText(`${deal} is over Qualification.`).count()) await page.keyboard.press('ArrowRight');
      await expect(overDiscovery).toBeAttached({ timeout: 1000 });
    }).toPass({ timeout: 8000 });
    await page.keyboard.press('Space');
    const discovery = page.getByRole('region', { name: 'Pipeline' }).getByRole('region', { name: 'Discovery' });
    await expect(discovery.getByRole('link', { name: deal })).toBeVisible();

    const moved = await card(page, deal);
    await moved.getByRole('button', { name: `Move ${deal} to another stage` }).click();
    await page.getByRole('menuitem', { name: 'Lost' }).click();
    const close = page.getByRole('dialog', { name: 'Mark as lost' });
    await expect(close.getByRole('button', { name: 'Confirm lost' })).toBeDisabled(); // L-4: a reason is required
    await close.getByLabel('Why was it lost?').fill('Chose an in-house team');
    await close.getByRole('button', { name: 'Confirm lost' }).click();
    const lost = page.getByRole('region', { name: 'Pipeline' }).getByRole('region', { name: 'Lost' });
    await expect(lost.getByRole('link', { name: deal })).toBeVisible();
    await expectAccessible(page);
  });
});
