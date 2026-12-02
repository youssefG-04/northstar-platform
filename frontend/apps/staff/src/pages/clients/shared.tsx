/** Shared pieces of the client (company) and contact screens (S-20, S-21 in their S0.8 form). */
import { ProblemError, type Schemas } from '@northstar/api-client';
import { type Formatters, type MessageKey } from '@northstar/i18n';
import { StatusBadge, type Tone } from '@northstar/ui';

export type Company = Schemas['CompanyOut'];
export type Contact = Schemas['ContactOut'];
export type Lifecycle = Company['lifecycle'];

export const LIFECYCLES: Lifecycle[] = ['prospect', 'client', 'former'];
export const CHANNELS = ['email', 'phone', 'whatsapp'] as const;
const LIFECYCLE_TONE: Record<Lifecycle, Tone> = { prospect: 'info', client: 'success', former: 'neutral' };

/** The name in the reader's language first; the other language as a secondary line when both exist. */
export function displayName(name: { en: string; ar: string }, locale: string): { primary: string; secondary: string } {
  const [first, second] = locale === 'ar' ? [name.ar, name.en] : [name.en, name.ar];
  return first ? { primary: first, secondary: second } : { primary: second, secondary: '' };
}

export function LifecycleBadge({ value, t }: { value: Lifecycle; t: Formatters['t'] }) {
  return <StatusBadge tone={LIFECYCLE_TONE[value]} label={t(`clients.lifecycle.${value}` as MessageKey)} />;
}

export function errorMessage(code: string | undefined, t: Formatters['t']): string {
  return t(`crm.error.${code ?? 'invalid'}` as MessageKey);
}

export interface ServerErrors {
  fields: Record<string, string>;
  /** The record that already uses a value (only when the caller may read it). */
  duplicateOf?: string;
  stale?: boolean;
  other?: string;
}

/** Field errors, duplicates (L-1) and stale versions from a failed create or update. */
export function serverErrors(error: unknown, t: Formatters['t'], fallback: string): ServerErrors {
  if (!(error instanceof ProblemError)) return { fields: {}, other: fallback };
  if (error.code === 'conflict.version_mismatch') return { fields: {}, stale: true };
  const fields: Record<string, string> = {};
  for (const e of error.body.errors ?? []) if (e.field) fields[e.field] ??= errorMessage(e.code, t);
  const duplicates = error.body.duplicates as { field: string; id?: string }[] | undefined;
  const duplicateOf = duplicates?.find((d) => d.id)?.id;
  if (Object.keys(fields).length) return { fields, ...(duplicateOf ? { duplicateOf } : {}) };
  return { fields, other: error.body.detail ?? error.body.title ?? fallback };
}
