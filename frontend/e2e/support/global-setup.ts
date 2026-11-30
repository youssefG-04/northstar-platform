/** Signs the Owner in once through the real API (password + TOTP), binds Nile Creative, and saves the session. */
import { request, type FullConfig } from '@playwright/test';

import { OWNER_STATE, seed } from './seed';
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
}
