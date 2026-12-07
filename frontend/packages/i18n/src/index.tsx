/**
 * The staff app's messages (ADR-0020; FRONTEND_ARCHITECTURE §8) on the shared formatters of ./core. The shared UI
 * components use only message keys that every app's catalogue has.
 *
 * Only the catalogue of the language in use is downloaded (each is a chunk of its own, about 25 KB), so adding
 * messages does not grow the first page for everyone. Until it arrives nothing is shown; when the language changes,
 * the previous one stays on screen until the next has arrived.
 */
import { useEffect, useMemo, useState, type ReactNode } from 'react';

import type en from '../messages/en.json';
import {
  CatalogProvider,
  formattersFor,
  useFormatters,
  type Digits,
  type Formatters as CoreFormatters,
  type Locale,
} from './core';

export { defaultDigits, directionFor, LOCALES, type Digits, type Locale, type MessageValues } from './core';

export type MessageKey = keyof typeof en;
export type Formatters = CoreFormatters<MessageKey>;
export type Catalog = Record<MessageKey, string>;

const LOADERS: Record<Locale, () => Promise<{ default: Catalog }>> = {
  en: () => import('../messages/en.json'),
  ar: () => import('../messages/ar.json'),
};
const loaded: Partial<Record<Locale, Catalog>> = {};

/** The catalogue of one language, downloaded once. */
export async function loadCatalog(locale: Locale): Promise<Catalog> {
  loaded[locale] ??= (await LOADERS[locale]()).default;
  return loaded[locale];
}

/** Formatters on a catalogue already at hand (tests, and code outside React). */
export function makeFormatters(locale: Locale, catalog: Catalog, digits?: Digits): Formatters {
  return formattersFor({ [locale]: catalog } as Record<Locale, Catalog>, locale, digits);
}

export function I18nProvider({ locale, digits, children }: { locale: Locale; digits?: Digits; children: ReactNode }) {
  const [shown, setShown] = useState<{ locale: Locale; catalog: Catalog } | null>(() => {
    const ready = loaded[locale];
    return ready ? { locale, catalog: ready } : null;
  });
  useEffect(() => {
    let current = true;
    void loadCatalog(locale).then((catalog) => {
      if (current) setShown((s) => (s?.locale === locale ? s : { locale, catalog }));
    });
    return () => {
      current = false;
    };
  }, [locale]);
  const catalogs = useMemo(
    () => (shown ? ({ [shown.locale]: shown.catalog } as Record<Locale, Catalog>) : null),
    [shown],
  );
  if (!shown || !catalogs) return null;
  return (
    <CatalogProvider catalogs={catalogs} locale={shown.locale} digits={digits}>
      {children}
    </CatalogProvider>
  );
}

export function useI18n(): Formatters {
  return useFormatters();
}
