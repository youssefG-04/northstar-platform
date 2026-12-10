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
  lotus: { email: string; totp_secret: string; organization: string };
  clients: { sun: string; oasis: string };
  portal: { sun_hotels: string; oasis_water: string; oasis_post: string };
  papyrus: { email: string; totp_secret: string; organization: string };
  scarab: { email: string; totp_secret: string; organization: string };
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
