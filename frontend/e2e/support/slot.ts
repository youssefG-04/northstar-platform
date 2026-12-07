/**
 * Where one e2e run lives, so two runs (two worktrees) can go side by side on one machine. NS_E2E_SLOT=0 (default)
 * keeps the original ports, database and cache; slot 1 moves all of them. Each value can still be set on its own.
 */
const SLOT = Number(process.env.NS_E2E_SLOT ?? '0');
if (!Number.isInteger(SLOT) || SLOT < 0 || SLOT > 1) throw new Error('NS_E2E_SLOT must be 0 or 1');

const port = (name: string, base: number): number => Number(process.env[name] ?? base + SLOT * 10);

export const API_PORT = port('NS_E2E_API_PORT', 8002);
export const WEB_PORT = port('NS_E2E_WEB_PORT', 4173);
export const PORTAL_PORT = port('NS_E2E_PORTAL_PORT', 4174); // the client portal, its own site (S1.9)
export const E2E_DB = process.env.NS_E2E_DB ?? (SLOT ? `northstar_s${SLOT}_e2e` : 'northstar_e2e');
// Valkey: 14 for slot 0 (as before), 6 for slot 1; the backend tests use 15 and 13..7, development 0.
export const E2E_CACHE_URL = process.env.NS_E2E_CACHE_URL ?? `redis://127.0.0.1:6379/${SLOT ? 6 : 14}`;
