import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const AUTH_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', '.auth');
export const OWNER_STATE = join(AUTH_DIR, 'owner.json');
export const SALES_STATE = join(AUTH_DIR, 'sales.json');
export const ADMIN_STATE = join(AUTH_DIR, 'admin.json');
export const HR_STATE = join(AUTH_DIR, 'hr.json');
export const PM_STATE = join(AUTH_DIR, 'pm.json');
export const FINANCE_STATE = join(AUTH_DIR, 'finance.json');

export interface Seed {
  password: string;
  owner: { email: string; totp_secret: string; recovery_codes: string[] };
  member: { email: string };
  sales: { email: string };
  admin: { email: string; totp_secret: string };
  hr: { email: string; totp_secret: string };
  pm: { email: string };
  finance: { email: string; totp_secret: string };
  people: { delta_rep: string; nile_designer: string };
  organizations: { nile: string; delta: string };
  companies: { nile_foods: string };
  commercial: { view_token: string; accept_token: string; draft_opportunity: string };
}

export function seed(): Seed {
  return JSON.parse(readFileSync(join(AUTH_DIR, 'seed.json'), 'utf8')) as Seed;
}

export const LOCALES = ['en', 'ar'] as const;
export const THEMES = ['light', 'dark'] as const;
