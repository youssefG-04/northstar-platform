import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const AUTH_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', '.auth');
export const OWNER_STATE = join(AUTH_DIR, 'owner.json');

export interface Seed {
  password: string;
  owner: { email: string; totp_secret: string; recovery_codes: string[] };
  member: { email: string };
  organizations: { nile: string; delta: string };
}

export function seed(): Seed {
  return JSON.parse(readFileSync(join(AUTH_DIR, 'seed.json'), 'utf8')) as Seed;
}

export const LOCALES = ['en', 'ar'] as const;
export const THEMES = ['light', 'dark'] as const;
