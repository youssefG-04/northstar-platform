/**
 * S1.10b: role homes (FR-ANA-05). The owner's home is the shell baseline (shell.spec.ts); here the other seven homes
 * in EN/AR x light/dark x desktop/mobile (axe), as Nile Creative's owner, account manager or designer sees them, and how the
 * homes behave: the homes one may open, the comparison, the drill-down to the records, and the clients by margin.
 * Server and browser see the seed's day.
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import {
  ACCOUNT_STATE,
  DESIGNER_STATE,
  FINANCE_STATE,
  LOCALES,
  OWNER_STATE,
  SEED_DAY_HEADERS,
  SEED_NOW,
  THEMES,
} from '../support/seed';

const atSeedDay = { timezoneId: 'Africa/Cairo', extraHTTPHeaders: SEED_DAY_HEADERS };

// The baselines are Nile Creative's, whose data no test changes and whose read models the seed built at a fixed time.
// Delta Studio's finance manager (whose data tests do change) is checked for behaviour only.
// Each home as someone who opens it in Nile Creative: the owner may open every home but the account manager's;
// My work is the designer's, who has tasks and a week of time.
const HOMES = [
  { view: 'finance', state: OWNER_STATE, en: 'Finance overview', ar: 'نظرة عامة على المالية' },
  { view: 'operations', state: OWNER_STATE, en: 'Operations overview', ar: 'نظرة عامة على العمليات' },
  { view: 'project', state: OWNER_STATE, en: 'My projects', ar: 'مشروعاتي' },
  { view: 'account', state: ACCOUNT_STATE, en: 'My clients', ar: 'عملائي' },
  { view: 'sales', state: OWNER_STATE, en: 'Sales overview', ar: 'نظرة عامة على المبيعات' },
  { view: 'people', state: OWNER_STATE, en: 'People overview', ar: 'نظرة عامة على الموظفين' },
  { view: 'member', state: DESIGNER_STATE, en: 'My work', ar: 'أعمالي' },
] as const;

for (const home of HOMES) {
  for (const locale of LOCALES) {
    for (const theme of THEMES) {
      test.describe(`${home.view} ${locale} ${theme}`, () => {
        test.use({ ...atSeedDay, storageState: home.state });

        test(`${home.view} home`, async ({ page }) => {
          await page.clock.setFixedTime(SEED_NOW);
          await prefer(page, locale, theme);
          await page.goto(`/?view=${home.view}`);
          await expect(page.getByRole('heading', { name: home[locale], level: 1 })).toBeVisible();
          await expect(
            page.getByRole('region', { name: locale === 'ar' ? 'يحتاج إلى انتباهك' : 'Needs your attention' }),
          ).toBeVisible();
          await expectDirection(page, locale);
          await expectAccessible(page);
          await expectNoHorizontalOverflow(page);
          await expect(page).toHaveScreenshot(`home-${home.view}-${locale}-${theme}.png`, { fullPage: true });
        });
      });
    }
  }
}

test.describe('the finance manager', () => {
  test.use({ ...atSeedDay, storageState: FINANCE_STATE });

  test('opens the finance home first, with what clients owe by how late it is', async ({ page }) => {
    await page.clock.setFixedTime(SEED_NOW);
    await prefer(page, 'en', 'light');
    await page.goto('/');
    await expect(page.getByRole('heading', { name: 'Finance overview', level: 1 })).toBeVisible();
    await expect(page.getByRole('navigation', { name: 'Homes' }).getByRole('button')).toHaveText([
      'Finance',
      'Agency',
      'My work',
    ]);
    await expect(page.getByRole('heading', { name: 'Receivables by how late they are', level: 2 })).toBeAttached();
    await expect(page.getByRole('region', { name: 'Receivables', exact: true })).toBeVisible();
  });
});

test.describe('home behaviour (Nile Creative owner)', () => {
  test.use({ ...atSeedDay, storageState: OWNER_STATE });

  const open = async (page: Page, path = '/') => {
    await page.clock.setFixedTime(SEED_NOW);
    await prefer(page, 'en', 'light');
    await page.goto(path);
    await expect(page.getByRole('heading', { name: 'Agency overview', level: 1 })).toBeVisible();
  };

  test('the owner opens the agency and finance homes', async ({ page }) => {
    await open(page);
    const homes = page.getByRole('navigation', { name: 'Homes' });
    await expect(homes.getByRole('button')).toHaveText([
      'Agency',
      'Finance',
      'Operations',
      'People',
      'Sales',
      'My projects',
      'My work',
    ]);
    await homes.getByRole('button', { name: 'Finance' }).click();
    await expect(page.getByRole('heading', { name: 'Finance overview', level: 1 })).toBeVisible();
    await expect(page).toHaveURL(/view=finance/);
  });

  test('figures compare with the months asked for, or with nothing', async ({ page }) => {
    await open(page);
    const revenue = page.getByRole('region', { name: 'Revenue billed' });
    await expect(revenue.getByText(/vs the months before|None in the months before/)).toBeVisible();
    await page.getByLabel('Compare with').selectOption('year');
    await expect(revenue.getByText(/last year/)).toBeVisible();
    await page.getByLabel('Compare with').selectOption('none');
    await expect(revenue.getByText(/vs |None in/)).toHaveCount(0);
    await expect(page.getByText(/^November 2026\. Updated/)).toBeVisible();
    // What clients owe is a figure of today, whatever the period.
    await page.getByLabel('Period').selectOption('last_quarter');
    await expect(page.getByText(/^July 2026 to September 2026/)).toBeVisible();
    await expect(page.getByRole('region', { name: 'Overdue receivables' }).getByText('As of today')).toBeVisible();
  });

  test('every tile leads to the records behind it', async ({ page }) => {
    await open(page);
    await page.getByRole('link', { name: 'Revenue billed: details' }).click();
    await expect(page.getByRole('heading', { name: 'Insights', level: 1 })).toBeVisible();
    await expect(page).toHaveURL(/\/insights\?view=profitability/);
  });

  test('clients by margin: a client whose margin is unknown is named, with why, never drawn as zero', async ({
    page,
  }) => {
    await open(page);
    const ranking = page.getByRole('region', { name: 'Clients by margin' });
    await expect(ranking.getByText('Unavailable (time without a standard cost rate):')).toBeVisible();
    await expect(ranking.getByRole('link', { name: 'Nile Foods' })).toBeVisible();
    await expect(ranking.getByRole('listitem')).toHaveCount(0); // no bar
    await expect(page.getByRole('region', { name: 'Capacity, next four weeks' }).getByRole('table')).toBeVisible();
    await expectAccessible(page);
  });
});
