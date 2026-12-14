/**
 * S1.13 part 5b: the critical journeys with the keyboard alone (ACCEPTANCE_CRITERIA §3: "manual keyboard pass on the
 * critical journeys, in EN and AR"; USER_JOURNEYS ★). No click and no mouse: a control is reached with Tab (or
 * Shift+Tab) in the page's own order, and must show where the focus is. What changes data runs once, on the desktop,
 * on records the other suites do not read.
 */
import { expect, test, type Locator, type Page } from '@playwright/test';

import { expectAccessible, prefer } from '../support/fixtures';
import {
  CLIENT_STATE,
  DESIGNER_STATE,
  HR_STATE,
  PORTAL,
  SALES_STATE,
  seed,
  SEED_DAY_HEADERS,
  SEED_NOW,
} from '../support/seed';

const TEXT = {
  en: {
    signIn: 'Sign in',
    email: 'Email',
    password: 'Password',
    code: 'Code',
    verify: 'Verify',
    skip: 'Skip to main content',
    leave: 'Leave',
    request: 'Request leave',
    from: 'From',
    to: 'To',
    send: 'Send for approval',
    pending: 'Pending',
  },
  ar: {
    signIn: 'تسجيل الدخول',
    email: 'البريد الإلكتروني',
    password: 'كلمة المرور',
    code: 'الرمز',
    verify: 'تحقق',
    skip: 'انتقل إلى المحتوى الرئيسي',
    leave: 'الإجازات',
    request: 'طلب إجازة',
    from: 'من',
    to: 'إلى',
    send: 'إرسال للاعتماد',
    pending: 'قيد الانتظار',
  },
} as const;

/** Tab (or Shift+Tab) until `target` has the focus, as someone without a mouse would; fails if it is never reached. */
async function tabTo(page: Page, target: Locator, { back = false, max = 120 } = {}): Promise<void> {
  for (let i = 0; i < max; i += 1) {
    if (await target.evaluate((el) => el === document.activeElement).catch(() => false)) {
      await expectFocusShown(page);
      return;
    }
    await page.keyboard.press(back ? 'Shift+Tab' : 'Tab');
  }
  throw new Error(`not reached with ${back ? 'Shift+Tab' : 'Tab'} in ${max} presses: ${target.toString()}`);
}

/** The focused control shows it (WCAG 2.4.7): an outline or a ring. */
async function expectFocusShown(page: Page): Promise<void> {
  const shown = await page.evaluate(() => {
    const el = document.activeElement as HTMLElement | null;
    if (!el || el === document.body) return 'nothing has the focus';
    const style = getComputedStyle(el);
    const outline = style.outlineStyle !== 'none' && parseFloat(style.outlineWidth) > 0;
    const ring = style.boxShadow !== 'none' && style.boxShadow !== '';
    return outline || ring ? '' : `${el.tagName.toLowerCase()} "${el.textContent?.trim().slice(0, 40) ?? ''}"`;
  });
  expect(shown, 'the focused control shows no focus').toBe('');
}

for (const locale of ['en', 'ar'] as const) {
  const t = TEXT[locale];

  test.describe(`keyboard ${locale}`, () => {
    test('J1: sign in with a password and two-factor', async ({ browser }, info) => {
      test.skip(info.project.name !== 'desktop', 'one run');
      const data = seed();
      const context = await browser.newContext({ storageState: { cookies: [], origins: [] } });
      const page = await context.newPage();
      await prefer(page, locale, 'light');
      await page.goto('/account/login');
      await tabTo(page, page.getByLabel(t.email));
      await page.keyboard.type(data.owner.email);
      await tabTo(page, page.getByLabel(t.password));
      await page.keyboard.type(data.password);
      await page.keyboard.press('Enter');
      const code = page.getByRole('textbox', { name: t.code, exact: true });
      await expect(code).toBeVisible({ timeout: 15_000 });
      await tabTo(page, code);
      // a recovery code (single use: auth.spec.ts takes the first), so that no code of the moment is used twice
      await page.keyboard.type(data.owner.recovery_codes[locale === 'en' ? 1 : 2] ?? '');
      await page.keyboard.press('Enter');
      await expect(page).not.toHaveURL(/\/account\//, { timeout: 15_000 });
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await context.close();
    });

    test('the skip link, then the navigation', async ({ browser }, info) => {
      test.skip(info.project.name !== 'desktop', 'the phone has no keyboard');
      const context = await browser.newContext({ storageState: DESIGNER_STATE });
      const page = await context.newPage();
      await prefer(page, locale, 'light');
      await page.goto('/');
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await page.keyboard.press('Tab');
      const skip = page.getByRole('link', { name: t.skip });
      await expect(skip).toBeFocused();
      await expect(skip).toBeVisible(); // shown when it has the focus
      await page.keyboard.press('Enter');
      await page.keyboard.press('Tab');
      expect(await page.evaluate(() => !!document.activeElement?.closest('main'))).toBe(true);
      // back to the navigation, and to another page
      await tabTo(page, page.getByRole('navigation').getByRole('link', { name: t.leave }), { back: true });
      await page.keyboard.press('Enter');
      await expect(page).toHaveURL(/\/leave/);
      await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
      await context.close();
    });

    test('the week: its weeks and its tasks reached with Tab', async ({ browser }, info) => {
      test.skip(info.project.name !== 'desktop', 'the phone has no keyboard');
      // the seed's week: the designer's, handed in and so locked (editing a day is in time.spec.ts)
      const context = await browser.newContext({
        storageState: DESIGNER_STATE,
        timezoneId: 'Africa/Cairo',
        extraHTTPHeaders: SEED_DAY_HEADERS,
      });
      const page = await context.newPage();
      await page.clock.setFixedTime(SEED_NOW);
      await prefer(page, locale, 'light');
      await page.goto('/time');
      const weeks = page.getByRole('navigation', { name: locale === 'en' ? 'Weeks' : 'الأسابيع' });
      await tabTo(page, weeks.getByRole('button').first());
      await tabTo(page, page.getByRole('table').getByRole('link').first());
      await context.close();
    });

    test('J7: a client opens what waits for them, and the change request dialog keeps the focus', async ({
      browser,
    }, info) => {
      test.skip(info.project.name !== 'desktop', 'the phone has no keyboard');
      const context = await browser.newContext({ storageState: CLIENT_STATE });
      const page = await context.newPage();
      await prefer(page, locale, 'light');
      await page.goto(`${PORTAL}/approvals`);
      const item = page.getByRole('main').getByRole('link', { name: /Winter offers post/ }); // a post (the seed's)
      await tabTo(page, item);
      await page.keyboard.press('Enter');
      await expect(page).toHaveURL(/\/approvals\/.+/);
      const request = page.getByRole('button', { name: locale === 'en' ? 'Request changes' : 'طلب تعديلات' });
      await tabTo(page, request);
      await page.keyboard.press('Enter');
      const dialog = page.getByRole('dialog');
      await expect(dialog).toBeVisible();
      for (let i = 0; i < 8; i += 1) {
        await page.keyboard.press('Tab');
        expect(await page.evaluate(() => !!document.activeElement?.closest('[role="dialog"]'))).toBe(true);
      }
      await page.keyboard.press('Escape');
      await expect(dialog).toBeHidden();
      await expect(request).toBeFocused(); // the focus goes back where it was
      await context.close();
    });
  });
}

test.describe('keyboard: J12 and J6, leave requested and approved', () => {
  test('in Arabic, the rep requests a day off, HR approves it, all with the keyboard', async ({ browser }, info) => {
    test.skip(info.project.name !== 'desktop', 'one run: it changes data');
    const t = TEXT.ar;
    // a Sunday 60 to 99 weeks ahead: no other test asks for it
    const day = new Date();
    day.setUTCDate(day.getUTCDate() + 7 * (60 + Math.floor(Math.random() * 40)) + ((7 - day.getUTCDay()) % 7));
    const iso = day.toISOString().slice(0, 10);

    const repContext = await browser.newContext({ storageState: SALES_STATE });
    const rep = await repContext.newPage();
    await prefer(rep, 'ar', 'light');
    await rep.goto('/leave');
    await tabTo(rep, rep.getByRole('button', { name: t.request }));
    await rep.keyboard.press('Enter');
    const dialog = rep.getByRole('dialog', { name: t.request });
    // a native date field is the browser's own keyboard control (its segments follow the browser's locale):
    // it is reached with Tab, and given its date as the browser would take it
    await tabTo(rep, dialog.getByLabel(t.from));
    await dialog.getByLabel(t.from).fill(iso);
    await tabTo(rep, dialog.getByLabel(t.to));
    await dialog.getByLabel(t.to).fill(iso);
    await tabTo(rep, dialog.getByRole('button', { name: t.send }));
    await rep.keyboard.press('Enter');
    await expect(dialog).toBeHidden();
    await expect(rep.getByRole('region').getByText(t.pending).first()).toBeVisible();
    await repContext.close();

    const hrContext = await browser.newContext({ storageState: HR_STATE });
    const hr = await hrContext.newPage();
    await prefer(hr, 'ar', 'light');
    await hr.goto('/approvals');
    const cards = hr.getByRole('listitem').filter({ hasText: seed().sales.email });
    await expect(cards.first()).toBeVisible();
    const waiting = await cards.count();
    await tabTo(hr, cards.first().getByRole('button', { name: 'موافقة' }));
    await hr.keyboard.press('Enter');
    await expect(cards).toHaveCount(waiting - 1);
    await expectAccessible(hr);
    await hrContext.close();
  });
});
