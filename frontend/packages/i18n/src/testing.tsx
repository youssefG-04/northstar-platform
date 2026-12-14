/** Both catalogues at once, for tests that render synchronously. Never imported by an app. */
import { type ReactNode } from 'react';

import ar from '../messages/ar.json';
import en from '../messages/en.json';
import { CatalogProvider, type Digits, type Locale } from './core';
import { makeFormatters, type Catalog, type Formatters } from './index';

export const CATALOGS: Record<Locale, Catalog> = { en, ar };
export { arabicPunctuation, argumentsOf, completePlurals, sameArguments, writtenInArabic } from './checks';

export function formatters(locale: Locale, digits?: Digits): Formatters {
  return makeFormatters(locale, CATALOGS[locale], digits);
}

export function TestI18nProvider({
  locale,
  digits,
  children,
}: {
  locale: Locale;
  digits?: Digits;
  children: ReactNode;
}) {
  return (
    <CatalogProvider catalogs={CATALOGS} locale={locale} digits={digits}>
      {children}
    </CatalogProvider>
  );
}
