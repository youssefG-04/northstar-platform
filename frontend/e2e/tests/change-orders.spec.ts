/**
 * S1.13 part 5d: a change order from start to finish (journey J8; FR-COM change orders, SOD-1, SOD-5), in English in
 * Lotus Agency and in Arabic in its twin, on Oasis Water's retainer (seeded active; no invoice run bills it here):
 * 1. The Owner drafts the change (four more posts at the rate-card price, added to the monthly allowance) and submits
 *    it; they cannot approve it.
 * 2. The finance manager, someone else, approves it.
 * 3. The Owner sends it to the client, in the language of the page.
 * 4. Oasis Water's portal user accepts it in the portal.
 * 5. The Owner applies it: the agreement has a second version with the posts, and the first is kept.
 * Each step's decision, review and status are checked in the language the journey runs in.
 */
import { expect, test, type Browser, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, prefer } from '../support/fixtures';
import { LOCALES, lotus, lotusStateOf, PORTAL, seed } from '../support/seed';
import { money, portalText, text, type Locale } from '../support/text';

const WORDS = {
  en: { title: 'Four more posts', reason: 'Oasis asked for weekly posts in August.', service: 'Social media design' },
  ar: {
    title: 'أربعة منشورات إضافية',
    reason: 'طلبت الواحة منشورًا كل أسبوع في أغسطس.',
    service: 'تصميم منشورات التواصل',
  },
} as const;
const CLIENT = { en: 'Karim Fathy', ar: 'كريم فتحي' } as const;

async function staff(browser: Browser, who: 'owner' | 'finance', locale: Locale): Promise<Page> {
  const context = await browser.newContext({ storageState: lotusStateOf(who, locale) });
  const page = await context.newPage();
  await prefer(page, locale, 'light');
  await page.goto(`/agreements/${lotus(locale).portal.oasis_agreement}`);
  return page;
}

for (const locale of LOCALES) {
  test.describe(`change orders: drafted, approved, accepted by the client, applied (Lotus Agency) ${locale}`, () => {
    test('a change order becomes the agreement’s second version', async ({ browser }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run: it changes data');
      const t = (key: string, values: Record<string, string | number> = {}) => text(locale, key, values);
      const words = WORDS[locale];
      const agency = lotus(locale);
      const delta = money(locale, 4 * 350_000); // four posts at the rate card's 3,500

      // 1. The Owner drafts the change and submits it.
      const owner = await staff(browser, 'owner', locale);
      const changes = owner.getByRole('region', { name: t('changeOrders.title') });
      await expect(changes.getByText(t('changeOrders.empty'))).toBeVisible();
      await changes.getByRole('button', { name: t('changeOrders.new') }).click();
      const create = owner.getByRole('dialog', { name: t('changeOrders.new') });
      await create.getByLabel(t('commercial.title')).fill(words.title);
      await create.getByLabel(t('changeOrders.reason')).fill(words.reason);
      await create.getByRole('button', { name: t('changeOrders.create') }).click();
      await expect(create).toBeHidden();
      const card = changes.getByRole('listitem').filter({ hasText: words.title });
      await expect(card.getByText(t('commercial.status.draft'))).toBeVisible();
      await card.getByRole('button', { name: t('commercial.lines.add') }).click();
      await card.getByLabel(t('commercial.lines.service'), { exact: true }).selectOption({ label: words.service });
      await card.getByLabel(t('changeOrders.delta')).fill('4');
      await card.getByRole('button', { name: t('commercial.lines.save') }).click();
      await expect(card.getByText(delta)).toBeVisible();
      await expectDirection(owner, locale);
      await expectAccessible(owner);
      await card.getByRole('button', { name: t('agreements.submit') }).click();
      await expect(card.getByText(t('commercial.status.submitted'))).toBeVisible();
      // SOD-1: whoever prepared it cannot approve it
      await expect(card.getByRole('button', { name: t('commercial.review.title') })).toHaveCount(0);

      // 2. The finance manager approves it.
      const finance = await staff(browser, 'finance', locale);
      const review = finance.getByRole('region', { name: t('changeOrders.title') }).getByRole('listitem');
      await review
        .filter({ hasText: words.title })
        .getByRole('button', { name: t('commercial.review.title') })
        .click();
      const dialog = finance.getByRole('dialog', { name: t('commercial.review.title') });
      await dialog.getByRole('button', { name: t('commercial.review.approve') }).click();
      await expect(dialog).toBeHidden();
      await expect(review.filter({ hasText: words.title }).getByText(t('commercial.status.approved'))).toBeVisible();
      await finance.context().close();

      // 3. The Owner sends it to the client, in the page's language.
      await owner.reload();
      await card.getByRole('button', { name: t('changeOrders.send') }).click();
      const send = owner.getByRole('dialog', { name: t('changeOrders.send') });
      await send.getByLabel(t('commercial.send.email')).fill(agency.oasis);
      await expect(send.getByLabel(t('proposals.language'))).toHaveValue(locale);
      await send.getByRole('button', { name: t('commercial.send.submit') }).click();
      await expect(send).toBeHidden();
      await expect(card.getByText(t('commercial.status.sent'))).toBeVisible();

      // 4. The client accepts it in the portal.
      const p = (key: string, values: Record<string, string | number> = {}) => portalText(locale, key, values);
      const clientContext = await browser.newContext();
      const client = await clientContext.newPage();
      await prefer(client, locale, 'light');
      await client.goto(`${PORTAL}/approvals`);
      await client.getByLabel(p('login.email')).fill(agency.oasis);
      await client.getByLabel(p('login.password')).fill(seed().password);
      await client.getByRole('button', { name: p('login.submit') }).click();
      await client.getByRole('link', { name: new RegExp(words.title) }).click();
      await expect(client.getByRole('heading', { name: words.title })).toBeVisible();
      await expect(client.getByText(p('kind.change_order'))).toBeVisible();
      await expect(client.getByText(words.service)).toBeVisible();
      await expectDirection(client, locale);
      await expectAccessible(client);
      await client.getByRole('button', { name: p('approval.accept') }).click();
      await expect(client.getByText(p('approval.decided.approved', { name: CLIENT[locale] }))).toBeVisible();
      await clientContext.close();

      // 5. The Owner applies it: a second version, the first kept.
      await owner.reload();
      await expect(card.getByText(t('commercial.status.client_approved'))).toBeVisible();
      await expect(card.getByText(t('changeOrders.decidedBy', { name: CLIENT[locale] }))).toBeVisible();
      await card.getByRole('button', { name: t('changeOrders.apply') }).click();
      await expect(card.getByText(t('commercial.status.applied'))).toBeVisible();
      await expect(owner.getByText(t('agreements.currentTerms', { n: 2 }))).toBeVisible();
      const history = owner.getByRole('region', { name: t('agreements.history') });
      await expect(history.getByText(t('commercial.version', { n: 1 }))).toBeVisible();
      await expect(history.getByText(t('commercial.status.superseded'))).toBeVisible();
      await expectAccessible(owner);
      await owner.context().close();
    });
  });
}
