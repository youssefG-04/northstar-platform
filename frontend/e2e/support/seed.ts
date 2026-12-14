import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { PORTAL_PORT } from './slot';

export const AUTH_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', '.auth');
export const OWNER_STATE = join(AUTH_DIR, 'owner.json');
export const SALES_STATE = join(AUTH_DIR, 'sales.json');
export const ADMIN_STATE = join(AUTH_DIR, 'admin.json');
export const HR_STATE = join(AUTH_DIR, 'hr.json');
export const PM_STATE = join(AUTH_DIR, 'pm.json');
export const FINANCE_STATE = join(AUTH_DIR, 'finance.json');
export const ACCOUNT_STATE = join(AUTH_DIR, 'account.json'); // Nile Creative's account manager (baselines)
export const DESIGNER_STATE = join(AUTH_DIR, 'designer.json'); // Nile Creative's designer, a team member (baselines)
export const LOTUS_STATE = join(AUTH_DIR, 'lotus.json'); // the owner of Lotus Agency, whose clients use the portal
export const CLIENT_STATE = join(AUTH_DIR, 'client.json'); // Sun Hotels' portal user (baselines)
export const PAPYRUS_STATE = join(AUTH_DIR, 'papyrus.json'); // Papyrus Studio's owner: a new organization, only looked at
export const SCARAB_STATE = join(AUTH_DIR, 'scarab.json'); // Scarab Media's owner: a new organization, set up in tests
/** The people who change data in the journeys, for the language they run in (S1.13 part 5d): Delta Studio's in
 * English, its twin's («دلتا ستوديو») in Arabic. */
export type Worker = 'sales' | 'admin' | 'hr' | 'pm' | 'finance';
export const WORKERS: readonly Worker[] = ['sales', 'admin', 'hr', 'pm', 'finance'];
export const stateOf = (who: Worker, locale: 'en' | 'ar'): string =>
  join(AUTH_DIR, locale === 'en' ? `${who}.json` : `${who}.ar.json`);
/** Lotus Agency's people for the language a journey runs in: its owner and its finance manager (who approves change
 * orders), in Lotus Agency in English and in its twin («لوتس للإبداع») in Arabic. */
export const lotusStateOf = (who: 'owner' | 'finance', locale: 'en' | 'ar'): string =>
  join(AUTH_DIR, `lotus${who === 'finance' ? '.finance' : ''}${locale === 'ar' ? '.ar' : ''}.json`);
export { PORTAL_PORT };
export const PORTAL = `http://localhost:${PORTAL_PORT}`;

export interface Seed {
  password: string;
  owner: { email: string; totp_secret: string; recovery_codes: string[] };
  member: { email: string };
  sales: { email: string };
  admin: { email: string; totp_secret: string };
  hr: { email: string; totp_secret: string };
  pm: { email: string };
  account: { email: string };
  designer: { email: string };
  finance: { email: string; totp_secret: string };
  people: { delta_rep: string; nile_designer: string };
  organizations: { nile: string; delta: string };
  companies: { nile_foods: string };
  commercial: { view_token: string; accept_token: string; draft_opportunity: string };
  lotus: LotusSeed;
  lotus_ar: LotusSeed;
  clients: { sun: string; oasis: string };
  portal: LotusSeed['portal'];
  papyrus: { email: string; totp_secret: string; organization: string };
  scarab: { email: string; totp_secret: string; organization: string };
  delta_ar: DeltaSeed;
}

interface DeltaSeed {
  organization: string;
  people: Record<Worker, { email: string; totp_secret?: string }>;
  rep: string;
  commercial: { accept_token: string; draft_opportunity: string };
}

/** Lotus Agency, or its twin for the Arabic runs. */
export interface LotusSeed {
  email: string;
  totp_secret: string;
  organization: string;
  finance: { email: string; totp_secret: string };
  oasis: string; // Oasis Water's portal user
  portal: { sun_hotels: string; oasis_water: string; oasis_post: string; oasis_agreement: string };
  support_reason: string;
}

export const lotus = (locale: 'en' | 'ar'): LotusSeed => (locale === 'ar' ? seed().lotus_ar : seed().lotus);

/** Delta Studio, or its twin for the Arabic runs: the organization, its people and its single-use data. */
export function delta(locale: 'en' | 'ar'): DeltaSeed {
  const data = seed();
  if (locale === 'ar') return data.delta_ar;
  return {
    organization: data.organizations.delta,
    people: { sales: data.sales, admin: data.admin, hr: data.hr, pm: data.pm, finance: data.finance },
    rep: data.people.delta_rep,
    commercial: { accept_token: data.commercial.accept_token, draft_opportunity: data.commercial.draft_opportunity },
  };
}

export function seed(): Seed {
  return JSON.parse(readFileSync(join(AUTH_DIR, 'seed.json'), 'utf8')) as Seed;
}

export const LOCALES = ['en', 'ar'] as const;
/** The day the seed was written for. Tests whose figures depend on "today" fix it in the browser and, with the
 * header, on the server (devtools/middleware.py; only browser-test servers honour it). */
export const SEED_NOW = new Date('2026-11-20T10:00:00Z');
export const SEED_DAY_HEADERS = { 'x-ns-fixed-now': SEED_NOW.toISOString() };
export const THEMES = ['light', 'dark'] as const;
