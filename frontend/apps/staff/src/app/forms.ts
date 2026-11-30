import { ProblemError, type AllauthError } from '@northstar/api-client';
import type { MessageKey } from '@northstar/i18n';

/** Maps allauth field errors to { field: message } (allauth messages are already localized by Accept-Language). */
export function allauthFieldErrors(errors: AllauthError[] | undefined): Record<string, string> {
  const out: Record<string, string> = {};
  for (const error of errors ?? []) out[error.param ?? 'form'] = out[error.param ?? 'form'] ?? error.message;
  return out;
}

/** The message to show for a failed API call: the server's localized Problem title, or a generic one. */
export function problemMessage(error: unknown, fallback: string): string {
  return error instanceof ProblemError ? (error.body.detail ?? error.body.title ?? fallback) : fallback;
}

export const ZOD_MESSAGES: Record<string, MessageKey> = {
  required: 'form.required',
  email: 'form.invalidEmail',
  password: 'form.passwordTooShort',
};
