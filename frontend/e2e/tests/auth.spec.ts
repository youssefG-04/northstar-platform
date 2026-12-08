import { expect, test } from '@playwright/test';

import { prefer } from '../support/fixtures';
import { seed } from '../support/seed';

test.describe('sign-in flows (J1)', () => {
  test('a team member signs in and lands in the shell', async ({ page }) => {
    const data = seed();
    await prefer(page, 'en', 'light');
    await page.goto('/');
    await expect(page).toHaveURL(/\/account\/login/);
    await page.getByLabel('Email').fill(data.member.email);
    await page.getByLabel('Password').fill(data.password);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('heading', { name: 'My work', level: 1 })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Account menu' })).toBeVisible(); // the shell, at any width
  });

  test('a wrong password is reported without saying which part was wrong', async ({ page }) => {
    const data = seed();
    await prefer(page, 'en', 'light');
    await page.goto('/account/login');
    await page.getByLabel('Email').fill(data.member.email);
    await page.getByLabel('Password').fill('not-the-password-1');
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByRole('alert')).toHaveText('The email or password is not correct.');
  });

  test('the owner passes the second factor with a recovery code and chooses an organization (Arabic)', async ({
    page,
    browserName,
  }, info) => {
    test.skip(
      info.project.name !== 'desktop' || browserName !== 'chromium',
      'one run is enough: recovery codes are single-use',
    );
    const data = seed();
    await prefer(page, 'ar', 'light');
    await page.goto('/account/login');
    await page.getByLabel('البريد الإلكتروني').fill(data.owner.email);
    await page.getByLabel('كلمة المرور').fill(data.password);
    await page.getByRole('button', { name: 'تسجيل الدخول' }).click();
    await expect(page).toHaveURL(/\/account\/mfa/);
    await page.getByLabel('الرمز').fill(data.owner.recovery_codes[0] ?? '');
    await page.getByRole('button', { name: 'تحقق' }).click();
    await expect(page.getByRole('heading', { name: 'اختر مؤسسة' })).toBeVisible();
    await page.getByRole('button', { name: 'Delta Studio' }).click();
    // The owner's home (S1.10b).
    await expect(page.getByRole('heading', { name: 'نظرة عامة على الوكالة', level: 1 })).toBeVisible();
  });

  test('reset requests get the same answer for unknown addresses', async ({ page }) => {
    await prefer(page, 'en', 'light');
    await page.goto('/account/password/forgot');
    await page.getByLabel('Email').fill('nobody@e2e.test');
    await page.getByRole('button', { name: 'Send reset link' }).click();
    await expect(page.getByRole('status')).toHaveText('If that address has an account, a reset link is on its way.');
  });
});
