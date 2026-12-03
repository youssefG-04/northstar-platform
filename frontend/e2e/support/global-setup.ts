/**
 * Signs the Owner in once through the real API (password + TOTP), binds Nile Creative, and saves the session. Signs
 * the sales rep in to Delta Studio (password only: the role needs no second factor) for tests that change data.
 */
import { request, type FullConfig } from '@playwright/test';

import { ADMIN_STATE, HR_STATE, OWNER_STATE, PM_STATE, SALES_STATE, seed } from './seed';
import { totp } from './totp';

export default async function globalSetup(config: FullConfig): Promise<void> {
  const baseURL = config.projects[0]?.use.baseURL;
  const data = seed();
  const context = await request.newContext(baseURL ? { baseURL } : {});
  const csrf = async () => (await context.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const post = async (url: string, body: unknown) =>
    context.post(url, { data: body, headers: { 'X-CSRFToken': await csrf(), 'Content-Type': 'application/json' } });

  await context.get('/_allauth/browser/v1/auth/session');
  const login = await post('/_allauth/browser/v1/auth/login', { email: data.owner.email, password: data.password });
  if (login.status() !== 401) throw new Error(`owner login should await MFA, got ${login.status()}`);
  const mfa = await post('/_allauth/browser/v1/auth/2fa/authenticate', { code: totp(data.owner.totp_secret) });
  if (mfa.status() !== 200) throw new Error(`MFA failed: ${mfa.status()} ${await mfa.text()}`);
  const bind = await post('/api/v1/session/organization', { organization_id: data.organizations.nile });
  if (bind.status() !== 200) throw new Error(`binding failed: ${bind.status()} ${await bind.text()}`);
  await context.storageState({ path: OWNER_STATE });
  await context.dispose();

  const sales = await request.newContext(baseURL ? { baseURL } : {});
  const salesCsrf = async () => (await sales.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const salesPost = async (url: string, body: unknown) =>
    sales.post(url, { data: body, headers: { 'X-CSRFToken': await salesCsrf(), 'Content-Type': 'application/json' } });
  await sales.get('/_allauth/browser/v1/auth/session');
  const salesLogin = await salesPost('/_allauth/browser/v1/auth/login', {
    email: data.sales.email,
    password: data.password,
  });
  if (salesLogin.status() !== 200)
    throw new Error(`sales login failed: ${salesLogin.status()} ${await salesLogin.text()}`);
  const salesBind = await salesPost('/api/v1/session/organization', { organization_id: data.organizations.delta });
  if (salesBind.status() !== 200) throw new Error(`sales binding failed: ${salesBind.status()}`);
  await sales.storageState({ path: SALES_STATE });
  await sales.dispose();

  // The Delta Studio admin changes the sales structure in tests (never Nile Creative, behind the baselines).
  const admin = await request.newContext(baseURL ? { baseURL } : {});
  const adminCsrf = async () => (await admin.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const adminPost = async (url: string, body: unknown) =>
    admin.post(url, { data: body, headers: { 'X-CSRFToken': await adminCsrf(), 'Content-Type': 'application/json' } });
  await admin.get('/_allauth/browser/v1/auth/session');
  await adminPost('/_allauth/browser/v1/auth/login', { email: data.admin.email, password: data.password });
  const adminMfa = await adminPost('/_allauth/browser/v1/auth/2fa/authenticate', {
    code: totp(data.admin.totp_secret),
  });
  if (adminMfa.status() !== 200) throw new Error(`admin MFA failed: ${adminMfa.status()}`);
  const adminBind = await adminPost('/api/v1/session/organization', { organization_id: data.organizations.delta });
  if (adminBind.status() !== 200) throw new Error(`admin binding failed: ${adminBind.status()}`);
  await admin.storageState({ path: ADMIN_STATE });
  await admin.dispose();

  // The Delta Studio HR manager edits profiles and personal data in tests (PERS).
  const hr = await request.newContext(baseURL ? { baseURL } : {});
  const hrCsrf = async () => (await hr.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const hrPost = async (url: string, body: unknown) =>
    hr.post(url, { data: body, headers: { 'X-CSRFToken': await hrCsrf(), 'Content-Type': 'application/json' } });
  await hr.get('/_allauth/browser/v1/auth/session');
  await hrPost('/_allauth/browser/v1/auth/login', { email: data.hr.email, password: data.password });
  const hrMfa = await hrPost('/_allauth/browser/v1/auth/2fa/authenticate', { code: totp(data.hr.totp_secret) });
  if (hrMfa.status() !== 200) throw new Error(`HR MFA failed: ${hrMfa.status()}`);
  const hrBind = await hrPost('/api/v1/session/organization', { organization_id: data.organizations.delta });
  if (hrBind.status() !== 200) throw new Error(`HR binding failed: ${hrBind.status()}`);
  await hr.storageState({ path: HR_STATE });
  await hr.dispose();

  // The Delta Studio project manager creates projects and deliverables in tests (password only).
  const pm = await request.newContext(baseURL ? { baseURL } : {});
  const pmCsrf = async () => (await pm.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
  const pmPost = async (url: string, body: unknown) =>
    pm.post(url, { data: body, headers: { 'X-CSRFToken': await pmCsrf(), 'Content-Type': 'application/json' } });
  await pm.get('/_allauth/browser/v1/auth/session');
  const pmLogin = await pmPost('/_allauth/browser/v1/auth/login', { email: data.pm.email, password: data.password });
  if (pmLogin.status() !== 200) throw new Error(`PM login failed: ${pmLogin.status()} ${await pmLogin.text()}`);
  const pmBind = await pmPost('/api/v1/session/organization', { organization_id: data.organizations.delta });
  if (pmBind.status() !== 200) throw new Error(`PM binding failed: ${pmBind.status()}`);
  await pm.storageState({ path: PM_STATE });
  await pm.dispose();
}
