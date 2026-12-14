/**
 * S1.9: the client portal, its own site (port 4174). Baselines in EN/AR x light/dark x desktop/mobile (axe), as Sun
 * Hotels' portal user at Lotus Agency (its own agency, so nothing here moves other screenshots): what waits for them,
 * a post to approve, a proposal, and their invoices with the statement. The staff side is seen by Lotus's owner.
 *
 * The journey, with Oasis Water (another client of Lotus, which the tests change), in English and, in Lotus's twin, in
 * Arabic (S1.13 part 5d):
 * 1. Its portal user signs in to the portal, sees only what was shared (N-19) and asks for changes, with a comment.
 * 2. The agency sees the decision and the comment on the deliverable, and answers the client.
 * 3. The client reads the answer; the agency then invites a colleague of theirs to the portal.
 */
import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import { CLIENT_STATE, LOCALES, LOTUS_STATE, lotus, lotusStateOf, PORTAL, seed, THEMES } from '../support/seed';
import { portalText, text } from '../support/text';

const FIXED = new Date('2026-11-20T10:00:00Z');

async function shot(page: Page, name: string): Promise<void> {
  await expectAccessible(page);
  await expectNoHorizontalOverflow(page);
  await expect(page).toHaveScreenshot(name, { fullPage: true });
}

for (const locale of LOCALES) {
  for (const theme of THEMES) {
    test.describe(`portal ${locale} ${theme}`, () => {
      test.use({ storageState: CLIENT_STATE });

      test.beforeEach(async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
      });

      test('home', async ({ page }) => {
        await page.goto(`${PORTAL}/`);
        await expect(page.getByRole('link', { name: /Winter offers post/ })).toBeVisible();
        await expectDirection(page, locale);
        await shot(page, `portal-home-${locale}-${theme}.png`);
      });

      test('a post to approve', async ({ page }) => {
        await page.goto(`${PORTAL}/approvals`);
        await page.getByRole('link', { name: /Winter offers post/ }).click();
        await expect(page.getByRole('heading', { name: /Winter offers post/ })).toBeVisible();
        await shot(page, `portal-approval-${locale}-${theme}.png`);
      });

      test('a proposal', async ({ page }) => {
        await page.goto(`${PORTAL}/approvals`);
        await page.getByRole('link', { name: /Spring campaign/ }).click();
        await expect(page.getByRole('heading', { name: /Spring campaign/ })).toBeVisible();
        await shot(page, `portal-proposal-${locale}-${theme}.png`);
      });

      test('invoices and the statement', async ({ page }) => {
        await page.goto(`${PORTAL}/invoices`);
        await expect(page.getByText(/LO-/).first()).toBeVisible();
        await shot(page, `portal-invoices-${locale}-${theme}.png`);
      });
    });

    test.describe(`portal, the agency's side ${locale} ${theme}`, () => {
      test.use({ storageState: LOTUS_STATE });

      test.beforeEach(async ({ page }) => {
        await page.clock.setFixedTime(FIXED);
        await prefer(page, locale, theme);
      });

      test('the portal brand', async ({ page }) => {
        await page.goto('/settings/portal');
        await expect(page.locator('#portal-accent')).toHaveValue(/0f766e$/); // the seeded accent;
        await shot(page, `portal-brand-${locale}-${theme}.png`);
      });

      test("a client's portal users", async ({ page }) => {
        await page.goto(`/clients/${seed().portal.sun_hotels}`);
        await expect(page.getByText('client@e2e.test')).toBeVisible();
        await shot(page, `portal-users-${locale}-${theme}.png`);
      });
    });
  }
}

/** The seeded words of Lotus Agency (English) and its twin (Arabic), and what the journey writes. */
const WORDS = {
  en: {
    project: 'Summer launch',
    post: 'Summer bottle post',
    message: 'The summer post, as discussed.',
    shared: 'We kept the blue from your brand book.',
    internal: /stock photo/,
    client: 'Karim Fathy',
    change: 'Make the bottle larger, please.',
    answer: 'Done: version 2 is on its way.',
    colleague: 'hana@oasis.example',
  },
  ar: {
    project: 'إطلاق الصيف',
    post: 'منشور زجاجة الصيف',
    message: 'منشور الصيف كما اتفقنا.',
    shared: 'حافظنا على الأزرق من دليل علامتكم التجارية.',
    internal: /صورة المخزون/,
    client: 'كريم فتحي',
    change: 'كبّروا الزجاجة من فضلكم.',
    answer: 'تم: النسخة الثانية في الطريق.',
    colleague: 'hana.ar@oasis.example',
  },
} as const;

for (const locale of LOCALES) {
  test.describe(`portal: a client asks for changes, the agency answers (Lotus Agency, Oasis Water) ${locale}`, () => {
    test('sign in, request changes, read the answer', async ({ browser }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      const agencySeed = lotus(locale);
      const words = WORDS[locale];
      const t = (key: string, values: Record<string, string | number> = {}) => text(locale, key, values);
      const p = (key: string, values: Record<string, string | number> = {}) => portalText(locale, key, values);

      // 1. The client signs in to the portal and sees what waits for them.
      const clientContext = await browser.newContext();
      const client = await clientContext.newPage();
      await prefer(client, locale, 'light');
      await client.goto(`${PORTAL}/approvals`);
      await expect(client.getByRole('heading', { name: p('login.title') })).toBeVisible();
      await client.getByLabel(p('login.email')).fill(agencySeed.oasis);
      await client.getByLabel(p('login.password')).fill(seed().password);
      await client.getByRole('button', { name: p('login.submit') }).click();
      await client.getByRole('link', { name: new RegExp(words.post) }).click();
      await expect(client.getByText(words.message)).toBeVisible();
      // N-19: the comment shown to the client is there; the team's internal one is not
      await expect(client.getByText(words.shared)).toBeVisible();
      await expect(client.getByText(words.internal)).toHaveCount(0);
      await expectDirection(client, locale);
      await expectAccessible(client);

      // Changes need a comment.
      await client.getByRole('button', { name: p('approval.requestChanges') }).click();
      const dialog = client.getByRole('dialog', { name: p('approval.requestChanges') });
      await dialog.getByRole('button', { name: p('approval.sendChanges') }).click();
      await expect(dialog.getByText(p('approval.changesRequired'))).toBeVisible();
      await dialog.getByLabel(p('approval.whatToChange')).fill(words.change);
      await dialog.getByRole('button', { name: p('approval.sendChanges') }).click();
      await expect(dialog).toBeHidden();
      await expect(client.getByText(p('approval.decided.changes_requested', { name: words.client }))).toBeVisible();
      await expect(client.getByRole('button', { name: p('approval.approve') })).toHaveCount(0);

      // 2. The agency sees the decision and the client's comment on the deliverable, and answers them.
      const agencyContext = await browser.newContext({ storageState: lotusStateOf('owner', locale) });
      const agency = await agencyContext.newPage();
      await prefer(agency, locale, 'light');
      await agency.goto('/projects');
      await agency
        .getByRole('row', { name: new RegExp(words.project) })
        .getByRole('link')
        .first()
        .click();
      await agency.getByRole('tab', { name: t('project.tab.deliverables') }).click();
      await agency.getByRole('link', { name: words.post }).click();
      const side = agency.getByRole('region', { name: t('clientReview.title') });
      await expect(side.getByText(t('clientReview.status.changes_requested'))).toBeVisible();
      await expect(side.getByText(words.change)).toBeVisible();
      await expect(side.getByText(t('clientReview.fromClient'))).toBeVisible();
      await side.getByRole('textbox', { name: t('clientReview.comment') }).fill(words.answer);
      await side.getByLabel(t('clientReview.showClient')).check();
      await side.getByRole('button', { name: t('clientReview.post') }).click();
      await expect(side.getByText(words.answer)).toBeVisible();
      await expectDirection(agency, locale);
      await expectAccessible(agency);

      // 3. The client reads the answer.
      await client.reload();
      await expect(client.getByText(words.answer)).toBeVisible();

      // The agency invites one of the client's colleagues; they will see only Oasis Water.
      await agency.goto(`/clients/${agencySeed.portal.oasis_water}`);
      const users = agency.getByRole('region', { name: t('portalUsers.title') });
      await users.getByLabel(t('portalUsers.email')).fill(words.colleague);
      await users.getByRole('button', { name: t('portalUsers.invite') }).click();
      await expect(
        users
          .getByRole('row', { name: new RegExp(words.colleague.replace(/\./g, '\\.')) })
          .getByText(t('portalUsers.status.invited')),
      ).toBeVisible();
      await expectAccessible(agency);
      await clientContext.close();
      await agencyContext.close();
    });
  });
}
