/** Pieces every portal page uses. */
import { $api, ProblemError, type Schemas } from '@northstar/api-client';
import { StatusBadge, type Tone } from '@northstar/ui';
import { useEffect } from 'react';

import { useT, type PortalKey } from './i18n';

export type Item = Schemas['PortalItem'];
export type Home = Schemas['PortalHome'];

export function useHome() {
  return $api.useQuery('get', '/api/v1/portal/home', {}, { retry: false });
}

/**
 * The agency's accent on buttons, links and focus, in the variant made readable for each theme (DESIGN_SYSTEM §9):
 * the server adjusted it against the theme's own text-on-brand colour.
 */
export function useBrand(home: Home | undefined): void {
  useEffect(() => {
    if (!home?.accent_light) return;
    const root = document.documentElement;
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const apply = () => {
      const theme = root.getAttribute('data-theme');
      const dark = theme ? theme === 'dark' : media.matches;
      const colour = dark ? home.accent_dark : home.accent_light;
      for (const token of ['primary', 'hover', 'pressed', 'text'])
        root.style.setProperty(`--ns-color-brand-${token}`, colour);
    };
    apply();
    media.addEventListener('change', apply);
    return () => media.removeEventListener('change', apply);
  }, [home?.accent_light, home?.accent_dark]);
}

const TONES: Record<Item['status'], Tone> = {
  open: 'warning',
  approved: 'success',
  changes_requested: 'info',
  declined: 'neutral',
};

export function ItemStatus({ status }: { status: Item['status'] }) {
  const { t } = useT();
  return <StatusBadge tone={TONES[status]} label={t(`status.${status}` as PortalKey)} />;
}

export function kindLabel(t: (key: PortalKey) => string, kind: Item['kind']): string {
  return t(`kind.${kind}` as PortalKey);
}

export function problemText(error: unknown, fallback: string): string {
  return error instanceof ProblemError ? (error.body.detail ?? error.body.title ?? fallback) : fallback;
}

/** { field: code } from a Problem's field errors. */
export function fieldCodes(error: unknown): Record<string, string> {
  const out: Record<string, string> = {};
  if (error instanceof ProblemError)
    for (const e of error.body.errors ?? []) if (e.field && e.code) out[e.field] ??= e.code;
  return out;
}
