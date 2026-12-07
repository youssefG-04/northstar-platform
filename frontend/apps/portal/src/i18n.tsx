/** The portal's own messages (SOD-8: no staff string ships to clients), on the shared formatters. */
import { CatalogProvider, useFormatters, type Formatters, type Locale } from '@northstar/i18n/core';
import type { ReactNode } from 'react';

import ar from './messages/ar.json';
import en from './messages/en.json';

export type PortalKey = keyof typeof en;
const CATALOGS: Record<Locale, Record<PortalKey, string>> = { en, ar };

export function PortalI18n({ locale, children }: { locale: Locale; children: ReactNode }) {
  return (
    <CatalogProvider catalogs={CATALOGS} locale={locale}>
      {children}
    </CatalogProvider>
  );
}

export function useT(): Formatters<PortalKey> {
  return useFormatters<PortalKey>();
}
