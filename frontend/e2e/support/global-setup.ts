/**
 * Signs each test person in once through the real API (password, and a TOTP code where the role needs one), binds their
 * organization and saves the session. The Owner reads Nile Creative, which is behind the visual baselines; everyone else
 * works in Delta Studio, where tests change data. Lotus Agency is the client portal's (its own agency, so the portal
 * changes no other screenshots). Papyrus Studio and Scarab Media were just created: the setup wizard's.
 */
import { request, type FullConfig } from '@playwright/test';

import {
  ACCOUNT_STATE,
  ADMIN_STATE,
  DESIGNER_STATE,
  CLIENT_STATE,
  FINANCE_STATE,
  HR_STATE,
  LOTUS_STATE,
  lotus as lotusOf,
  lotusStateOf,
  OWNER_STATE,
  PAPYRUS_STATE,
  PM_STATE,
  SALES_STATE,
  SCARAB_STATE,
  seed,
  delta as deltaOf,
  stateOf,
  WORKERS,
} from './seed';
import { forgetViolations } from './csp';
import { totp } from './totp';

interface Person {
  email: string;
  totp_secret?: string;
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  forgetViolations();
  const baseURL = config.projects[0]?.use.baseURL;
  const data = seed();

  const signIn = async (person: Person, organization: string, path: string) => {
    const context = await request.newContext(baseURL ? { baseURL } : {});
    const post = async (url: string, body: unknown, expected: number) => {
      const csrf = (await context.storageState()).cookies.find((c) => c.name === 'csrftoken')?.value ?? '';
      const response = await context.post(url, {
        data: body,
        headers: { 'X-CSRFToken': csrf, 'Content-Type': 'application/json' },
      });
      if (response.status() !== expected)
        throw new Error(`${person.email}: ${url} answered ${response.status()}: ${await response.text()}`);
    };
    await context.get('/_allauth/browser/v1/auth/session');
    const login = { email: person.email, password: data.password };
    await post('/_allauth/browser/v1/auth/login', login, person.totp_secret ? 401 : 200); // 401: a code is awaited
    if (person.totp_secret)
      await post('/_allauth/browser/v1/auth/2fa/authenticate', { code: totp(person.totp_secret) }, 200);
    await post('/api/v1/session/organization', { organization_id: organization }, 200);
    await context.storageState({ path });
    await context.dispose();
  };

  const { nile, delta } = data.organizations;
  await signIn(data.owner, nile, OWNER_STATE);
  await signIn(data.account, nile, ACCOUNT_STATE);
  await signIn(data.designer, nile, DESIGNER_STATE);
  await signIn(data.sales, delta, SALES_STATE);
  await signIn(data.admin, delta, ADMIN_STATE);
  await signIn(data.hr, delta, HR_STATE);
  await signIn(data.pm, delta, PM_STATE);
  await signIn(data.finance, delta, FINANCE_STATE);
  // the same people in Delta Studio's twin, for the journeys' Arabic runs (S1.13 part 5d)
  const twin = deltaOf('ar');
  for (const who of WORKERS) await signIn(twin.people[who], twin.organization, stateOf(who, 'ar'));
  // Lotus Agency and its client's portal user (the portal shares the site's cookies: same host, another port)
  await signIn(data.lotus, data.lotus.organization, LOTUS_STATE);
  await signIn({ email: data.clients.sun }, data.lotus.organization, CLIENT_STATE);
  // Lotus's finance manager, and both in Lotus's twin, for the journeys' Arabic runs (S1.13 part 5d)
  for (const locale of ['en', 'ar'] as const) {
    const agency = lotusOf(locale);
    if (locale === 'ar') await signIn(agency, agency.organization, lotusStateOf('owner', 'ar'));
    await signIn(agency.finance, agency.organization, lotusStateOf('finance', locale));
  }
  // two organizations just created, for the setup wizard
  await signIn(data.papyrus, data.papyrus.organization, PAPYRUS_STATE);
  await signIn(data.scarab, data.scarab.organization, SCARAB_STATE);
}
