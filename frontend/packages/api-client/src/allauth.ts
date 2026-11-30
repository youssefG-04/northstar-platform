/**
 * django-allauth headless, browser client (ADR-0013). Hand-written because allauth's endpoints are not part of our
 * OpenAPI document; the same request policy applies. Responses follow allauth's envelope: {status, data, meta} on
 * success, {status, errors} on 400, and {status: 401, data: {flows}} while a flow (for example MFA) is pending.
 */
import { applyPolicy } from './http';

const BASE = '/_allauth/browser/v1';

export interface AllauthFlow {
  id: string;
  is_pending?: boolean;
  types?: string[];
}

export interface AllauthError {
  message: string;
  code: string;
  param?: string;
}

export interface AllauthResponse<T = Record<string, unknown>> {
  status: number;
  data?: T & { flows?: AllauthFlow[] };
  meta?: Record<string, unknown> & { is_authenticated?: boolean };
  errors?: AllauthError[];
}

async function call<T = Record<string, unknown>>(
  method: string,
  path: string,
  body?: unknown,
): Promise<AllauthResponse<T>> {
  const init: RequestInit = { method, credentials: 'same-origin', headers: { 'Content-Type': 'application/json' } };
  if (body !== undefined) init.body = JSON.stringify(body);
  const url = new URL(BASE + path, globalThis.location?.origin ?? 'http://localhost');
  const response = await fetch(applyPolicy(new Request(url, init)));
  let payload: AllauthResponse<T>;
  try {
    payload = (await response.json()) as AllauthResponse<T>;
  } catch {
    payload = { status: response.status };
  }
  return { ...payload, status: response.status };
}

export const pendingFlow = (r: AllauthResponse): string | undefined =>
  r.status === 401 ? r.data?.flows?.find((f) => f.is_pending)?.id : undefined;

export const allauth = {
  /** Also sets the CSRF cookie; call once when the app starts. */
  session: () => call('GET', '/auth/session'),
  login: (email: string, password: string) => call('POST', '/auth/login', { email, password }),
  mfaAuthenticate: (code: string) => call('POST', '/auth/2fa/authenticate', { code }),
  logout: () => call('DELETE', '/auth/session'),
  signup: (email: string, password: string) => call('POST', '/auth/signup', { email, password }),
  verifyEmail: (key: string) => call('POST', '/auth/email/verify', { key }),
  requestPasswordReset: (email: string) => call('POST', '/auth/password/request', { email }),
  resetPassword: (key: string, password: string) => call('POST', '/auth/password/reset', { key, password }),
  reauthenticate: (password: string) => call('POST', '/auth/reauthenticate', { password }),
  totp: () => call<{ secret?: string; totp_url?: string }>('GET', '/account/authenticators/totp'),
  activateTotp: (code: string) => call('POST', '/account/authenticators/totp', { code }),
  recoveryCodes: () => call<{ unused_codes?: string[] }>('GET', '/account/authenticators/recovery-codes'),
  generateRecoveryCodes: () => call<{ unused_codes?: string[] }>('POST', '/account/authenticators/recovery-codes'),
};
