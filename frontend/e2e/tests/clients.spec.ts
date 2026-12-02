/**
 * S0.8 proof slice: clients (companies) and contacts in EN/AR x light/dark x desktop/mobile, with axe and visual
 * baselines; then the main journeys. Tests that change data run as the sales rep of Delta Studio, so the Nile
 * Creative data behind the baselines never changes.
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, OWNER_STATE, SALES_STATE, seed, THEMES } from '../support/seed';

const unique = () => Math.random().toString(36).slice(2, 8);

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`${locale} ${theme}`, () => {
      test.use({ storageState: OWNER_STATE });

      test('clients index', async ({ page }) => {
        await prefer(page, locale, theme);
        await page.goto('/clients');
        const grid = page.getByRole('grid');
        await expect(grid.getByRole('row')).toHaveCount(9); // header + 8 seeded clients
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`clients-${locale}-${theme}.png`, { fullPage: true });
      });

      test('client record', async ({ page }) => {
        await prefer(page, locale, theme);
        await page.goto(`/clients/${seed().companies.nile_foods}`);
        await expect(page.getByRole('heading', { level: 1 })).toHaveText(
          locale === 'ar' ? 'شركة النيل للأغذية' : 'Nile Foods',
        );
        await expect(page.getByRole('grid').getByRole('row')).toHaveCount(4); // header + 3 contacts
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`client-${locale}-${theme}.png`, { fullPage: true });
      });
    });
  }
}

test.describe('clients: reading', () => {
  test.use({ storageState: OWNER_STATE });

  test('search finds an Arabic name typed with other letter forms', async ({ page }) => {
    await prefer(page, 'ar', 'light');
    await page.goto('/clients');
    await page.getByLabel('ابحث في العملاء').fill('النيل للاغذيه'); // no hamza, haa for taa marbuta
    await expect(page).toHaveURL(/q=/);
    const grid = page.getByRole('grid');
    await expect(grid.getByRole('row')).toHaveCount(2);
    await expect(grid.getByRole('link', { name: /شركة النيل للأغذية/ })).toBeVisible();
    await page.getByLabel('المرحلة').selectOption('former');
    await expect(page.getByRole('button', { name: 'مسح التصفية' })).toBeVisible(); // no results
  });

  test('a phone typed in Arabic-Indic digits reads in its typed order in both languages', async ({ page }) => {
    for (const locale of LOCALES) {
      await prefer(page, locale, 'light');
      await page.goto(`/clients/${seed().companies.nile_foods}`);
      const cell = page.getByText('٠١٠٠ ٢٣٤ ٥٦٧٨', { exact: true });
      await expect(cell).toBeVisible();
      // Arabic-Indic digit groups read right to left: the first group typed (٠١٠٠) must sit at the right.
      const [first, last] = await cell.evaluate((el) => {
        const text = el.firstChild as Text;
        const box = (start: number, end: number) => {
          const range = document.createRange();
          range.setStart(text, start);
          range.setEnd(text, end);
          return range.getBoundingClientRect().left;
        };
        return [box(0, 4), box(text.length - 4, text.length)];
      });
      expect(first).toBeGreaterThan(last);
    }
  });

  test('export downloads a spreadsheet-safe CSV', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    await page.getByRole('button', { name: 'Export' }).click();
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('menuitem', { name: 'Export clients (CSV)' }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^companies-\d{4}-\d{2}-\d{2}\.csv$/);
    const text = await (await download.createReadStream()).toArray().then((c) => Buffer.concat(c).toString('utf8'));
    expect(text.startsWith('﻿Name (English),Name (Arabic)')).toBe(true);
    expect(text).toContain('Nile Foods,شركة النيل للأغذية,Client');
  });
});

test.describe('clients: changing data (sales rep, Delta Studio)', () => {
  test.use({ storageState: SALES_STATE });

  async function createClient(page: Page, name: string, website: string): Promise<void> {
    await page.getByRole('button', { name: 'New client' }).first().click();
    const dialog = page.getByRole('dialog', { name: 'New client' });
    await dialog.getByLabel('Name in English').fill(name);
    await dialog.getByLabel('Website').fill(website);
    await dialog.getByRole('button', { name: 'Create client' }).click();
  }

  test('a rep creates a client, and a duplicate is refused with a link to the first', async ({ page }) => {
    const id = unique();
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    await createClient(page, `Atlas Media ${id}`, `atlas-${id}.example`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Atlas Media ${id}`);
    const first = page.url();

    await page.getByRole('link', { name: 'All clients' }).click();
    await createClient(page, `Atlas Media Group ${id}`, `https://www.atlas-${id}.example/about`);
    const dialog = page.getByRole('dialog', { name: 'New client' });
    await expect(dialog.getByRole('alert').first()).toContainText('Website: Another record already uses this.');
    await expect(dialog.getByLabel('Website')).toHaveAttribute('aria-invalid', 'true');
    await dialog.getByRole('link', { name: 'Open the existing record' }).click();
    await expect(page).toHaveURL(first);
  });

  test('an import with one bad row saves nothing; the corrected file imports every row', async ({ page }) => {
    const id = unique();
    const rows = [
      `Import One ${id},one-${id}.example,`,
      `Import Two ${id},two-${id}.example,not-an-email`,
      `Import Three ${id},,`,
    ];
    const file = (lines: string[]) => ({
      name: 'clients.csv',
      mimeType: 'text/csv',
      buffer: Buffer.from(['Name (English),Website,Email', ...lines].join('\n')),
    });
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    await page.getByRole('button', { name: 'Import' }).click();
    await page.getByRole('menuitem', { name: 'Import clients' }).click();
    const dialog = page.getByRole('dialog', { name: 'Import clients' });
    await dialog.getByLabel('CSV file').setInputFiles(file(rows));
    await dialog.getByRole('button', { name: 'Check file' }).click();
    await expect(dialog.getByText('1 problem found.', { exact: false })).toBeVisible();
    await expect(dialog.getByRole('row', { name: /3 Email Enter an email address/ })).toBeVisible();

    await dialog
      .getByLabel('CSV file')
      .setInputFiles(file([rows[0] ?? '', `Import Two ${id},two-${id}.example,`, rows[2] ?? '']));
    await dialog.getByRole('button', { name: 'Check file' }).click();
    await expect(dialog.getByText('3 rows are ready to import.')).toBeVisible();
    await dialog.getByRole('button', { name: 'Import 3 rows' }).click();
    await expect(dialog.getByRole('status')).toHaveText('3 records imported.');
    await dialog.getByRole('button', { name: 'Close' }).last().click();
    await page.getByLabel('Search clients').fill(id);
    await expect(page.getByRole('grid').getByRole('row')).toHaveCount(4);
  });

  test('saving over a newer version asks to reload instead of overwriting', async ({ page }) => {
    const id = unique();
    await prefer(page, 'en', 'light');
    await page.goto('/clients');
    await createClient(page, `Stale Co ${id}`, '');
    await expect(page.getByRole('heading', { level: 1 })).toHaveText(`Stale Co ${id}`);
    await page.getByRole('button', { name: 'Edit' }).click();
    const dialog = page.getByRole('dialog', { name: 'Edit client' });

    // Someone else saves first (same API, another request).
    const companyId = page.url().split('/').pop() ?? '';
    const cookies = await page.context().cookies();
    const csrf = cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
    const other = await page.request.patch(`/api/v1/companies/${companyId}`, {
      data: { industry: 'Media' },
      headers: { 'If-Match': '"1"', 'X-CSRFToken': csrf, 'Content-Type': 'application/json' },
    });
    expect(other.status()).toBe(200);

    await dialog.getByLabel('Industry').fill('Advertising');
    await dialog.getByRole('button', { name: 'Save changes' }).click();
    await expect(dialog.getByRole('alert')).toContainText('Someone changed this record after you opened it.');
    await dialog.getByRole('button', { name: 'Reload' }).click();
    await expect(page.getByText('Media', { exact: true })).toBeVisible();
  });
});
