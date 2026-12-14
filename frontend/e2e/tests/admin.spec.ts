/**
 * S1.12 part 1: Settings, administration (S-75): the subscription. As Nile Creative's owner on the pilot plan, which
 * includes everything: the plan, what it includes, and seats and storage used, in EN/AR x light/dark x
 * desktop/mobile (axe). The figures used are masked in the screenshots: other tests upload files and invite people.
 * Plans narrowed by the operator (AI or the portal left out, seats or storage reached) are covered by
 * backend/tests/test_subscription.py.
 *
 * S1.12 part 2: the organization's export, asked for by Lotus Agency's owner (another organization, so Nile's
 * screenshots never show an export). The password is asked for when the sign-in is not recent (step-up). No worker
 * runs in browser tests, so the export stays waiting; building, the archive and the download link are covered by
 * backend/tests/test_export.py.
 *
 * S1.12 part 3: support access. Lotus Agency's owner approves the request Northstar support made in the seed (with the
 * password when asked), then ends it. The second project finds it ended. The operator's side (read-only, every read
 * listed, the end of the access) is covered by backend/tests/test_support_access.py.
 *
 * The export and support access run in English and, in Lotus's twin, in Arabic (S1.13 part 5d).
 */
import { expect, test } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { LOCALES, lotus, lotusStateOf, OWNER_STATE, SEED_DAY_HEADERS, SEED_NOW, THEMES, seed } from '../support/seed';
import { branch, escape, pattern, text } from '../support/text';

const atSeedDay = { timezoneId: 'Africa/Cairo', extraHTTPHeaders: SEED_DAY_HEADERS };
const TEXT = {
  en: { title: 'Administration', subscription: 'Subscription', plan: 'Pilot', ai: 'AI assistant: included' },
  ar: {
    title: 'الإدارة',
    subscription: 'الاشتراك',
    plan: 'تجريبية للمرحلة الأولى',
    ai: 'مساعد الذكاء الاصطناعي: مشمول',
  },
} as const;

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`admin ${locale} ${theme}`, () => {
      test.use({ ...atSeedDay, storageState: OWNER_STATE });

      test('the subscription: plan, what it includes, seats and storage', async ({ page }) => {
        const text = TEXT[locale];
        await page.clock.setFixedTime(SEED_NOW);
        await prefer(page, locale, theme);
        await page.goto('/settings/admin');
        await expect(page.getByRole('heading', { name: text.title, level: 1 })).toBeVisible();
        await expect(page.getByRole('heading', { name: text.subscription })).toBeVisible();
        await expect(page.getByText(new RegExp(`^${text.plan} · `))).toBeVisible();
        await expect(page.getByText(text.ai)).toBeVisible();
        await expect(page.locator('meter')).toHaveCount(2);
        if (locale === 'en') {
          await expect(page.getByText(/^\d+ of 25$/)).toBeVisible(); // seats
          await expect(page.getByText(/^[\d.]+ GB of 50 GB$/)).toBeVisible(); // storage
        }
        await expectDirection(page, locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
        await expect(page).toHaveScreenshot(`admin-${locale}-${theme}.png`, {
          fullPage: true,
          mask: [page.locator('dd .ns-tabular'), page.locator('meter')],
        });
      });
    });
  }
}

for (const locale of LOCALES) {
  const t = (key: string, values: Record<string, string | number> = {}) => text(locale, key, values);

  test.describe(`organization export ${locale}`, () => {
    test.use({ storageState: lotusStateOf('owner', locale) });

    test('the owner prepares an export, confirming the password when asked', async ({ page }) => {
      await prefer(page, locale, 'light');
      await page.goto('/settings/admin');
      const section = page.getByRole('region', { name: t('admin.export') });
      const prepare = section.getByRole('button', { name: t('admin.export.prepare') });
      const statuses = [t('admin.export.status.queued'), t('admin.export.status.running')].map(escape).join('|');
      const waiting = section.getByText(new RegExp(`^(${statuses})$`)).first();
      // The first project asks; the second finds that export still waiting (one at a time), with the button disabled.
      await expect(section.getByText(t('admin.export.none')).or(waiting)).toBeVisible();
      if (await prepare.isEnabled()) {
        await prepare.click();
        const dialog = page.getByRole('dialog', { name: t('auth.stepUp.title') });
        await expect(dialog.or(waiting)).toBeVisible();
        if (await dialog.isVisible()) {
          await dialog.getByLabel(t('auth.password')).fill(seed().password);
          await dialog.getByRole('button', { name: t('auth.stepUp.submit') }).click();
        }
      }
      await expect(waiting).toBeVisible();
      await expect(section.getByRole('status')).toHaveText(t('admin.export.preparing'));
      await expect(prepare).toBeDisabled();
      await expectDirection(page, locale);
      await expectAccessible(page);
    });
  });

  test.describe(`support access ${locale}`, () => {
    test.use({ storageState: lotusStateOf('owner', locale) });

    test('the owner approves a support request, then ends it', async ({ page }) => {
      const operator = 'Mona Adel';
      await prefer(page, locale, 'light');
      await page.goto('/settings/admin');
      const section = page.getByRole('region', { name: t('admin.support'), exact: true });
      await expect(section.getByText(operator)).toBeVisible();
      await expect(
        section.getByText(t('admin.support.reason', { reason: lotus(locale).support_reason })),
      ).toBeVisible();
      const approve = section.getByRole('button', { name: t('admin.support.approveLabel', { name: operator }) });
      const ended = section.getByText(t('admin.support.status.revoked'));
      // The first project approves and ends it; the second finds it ended.
      await expect(approve.or(ended)).toBeVisible();
      if (await approve.isVisible()) {
        await expect(section.getByText(t('admin.support.status.requested'))).toBeVisible();
        await approve.click();
        const dialog = page.getByRole('dialog', { name: t('auth.stepUp.title') });
        const open = section.getByText(pattern(locale, 'admin.support.status.active'));
        await expect(dialog.or(open)).toBeVisible();
        if (await dialog.isVisible()) {
          await dialog.getByLabel(t('auth.password')).fill(seed().password);
          await dialog.getByRole('button', { name: t('auth.stepUp.submit') }).click();
        }
        await expect(open).toBeVisible();
        await expect(section.getByText(branch(locale, 'admin.support.reads', ['=0', 'zero']))).toBeVisible();
        await expectAccessible(page);
        await section.getByRole('button', { name: t('admin.support.revokeLabel', { name: operator }) }).click();
      }
      await expect(ended).toBeVisible();
      await expect(section.getByRole('button', { name: pattern(locale, 'admin.support.approveLabel') })).toHaveCount(0);
    });
  });
}
