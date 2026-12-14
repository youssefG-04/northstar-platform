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
import { date, pattern, text } from '../support/text';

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

for (const locale of LOCALES) {
  test.describe(`home behaviour (Nile Creative owner) ${locale}`, () => {
    test.use({ ...atSeedDay, storageState: OWNER_STATE });
    const t = (key: string, values?: Record<string, string | number>) => text(locale, key, values);
    const month = (iso: string) => date(locale, iso, { month: 'long', year: 'numeric' });
    /** A tile's comparison: up, down, the same or from none, against `against` (any when not given). */
    const comparison = (against?: string) =>
      new RegExp(
        ['home.delta.up', 'home.delta.down', 'home.delta.same', 'home.delta.fromNone']
          .map((key) => pattern(locale, key, against ? { against } : {}).source)
          .join('|'),
      );

    const open = async (page: Page, path = '/') => {
      await page.clock.setFixedTime(SEED_NOW);
      await prefer(page, locale, 'light');
      await page.goto(path);
      await expect(page.getByRole('heading', { name: t('home.heading.owner'), level: 1 })).toBeVisible();
    };

    test('the owner opens the agency and finance homes', async ({ page }) => {
      await open(page);
      const homes = page.getByRole('navigation', { name: t('home.views') });
      await expect(homes.getByRole('button')).toHaveText(
        ['owner', 'finance', 'operations', 'people', 'sales', 'project', 'member'].map((v) => t(`home.tab.${v}`)),
      );
      await homes.getByRole('button', { name: t('home.tab.finance') }).click();
      await expect(page.getByRole('heading', { name: t('home.heading.finance'), level: 1 })).toBeVisible();
      await expect(page).toHaveURL(/view=finance/);
    });

    test('figures compare with the months asked for, or with nothing', async ({ page }) => {
      await open(page);
      const revenue = page.getByRole('region', { name: t('home.tile.revenue') });
      await expect(revenue.getByText(comparison(t('home.against.previous')))).toBeVisible();
      await page.getByLabel(t('home.compare')).selectOption('year');
      await expect(revenue.getByText(comparison(t('home.against.year')))).toBeVisible();
      await page.getByLabel(t('home.compare')).selectOption('none');
      await expect(revenue.getByText(comparison())).toHaveCount(0);
      const november = pattern(locale, 'home.refreshedAlone', { range: month('2026-11-15') });
      await expect(page.getByText(new RegExp(`^${november.source}`))).toBeVisible();
      // What clients owe is a figure of today, whatever the period.
      await page.getByLabel(t('home.period')).selectOption('last_quarter');
      const quarter = t('home.range', { start: month('2026-07-15'), end: month('2026-09-15') });
      await expect(page.getByText(quarter, { exact: false }).first()).toBeVisible();
      await expect(
        page.getByRole('region', { name: t('home.tile.overdue') }).getByText(t('home.asOfToday')),
      ).toBeVisible();
    });

    test('every tile leads to the records behind it', async ({ page }) => {
      await open(page);
      await page.getByRole('link', { name: t('home.drillTo', { label: t('home.tile.revenue') }) }).click();
      await expect(page.getByRole('heading', { name: t('insights.title'), level: 1 })).toBeVisible();
      await expect(page).toHaveURL(/\/insights\?view=profitability/);
    });

    test('clients by margin: a client whose margin is unknown is named, with why, never drawn as zero', async ({
      page,
    }) => {
      await open(page);
      const ranking = page.getByRole('region', { name: t('home.ranking') });
      const reasons = t('insights.reason.missing_cost_rates');
      await expect(ranking.getByText(t('home.ranking.noMargin', { reasons }))).toBeVisible();
      await expect(
        ranking.getByRole('link', { name: locale === 'ar' ? 'شركة النيل للأغذية' : 'Nile Foods' }),
      ).toBeVisible();
      await expect(ranking.getByRole('listitem')).toHaveCount(0); // no bar
      await expect(page.getByRole('region', { name: t('home.capacity') }).getByRole('table')).toBeVisible();
      await expectAccessible(page);
    });
  });
}
