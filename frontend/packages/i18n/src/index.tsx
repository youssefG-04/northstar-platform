/**
 * Internationalization (ADR-0020; FRONTEND_ARCHITECTURE §8): ICU messages through FormatJS, Arabic plural categories,
 * and formatters that respect the user's digit preference (Western or Arabic-Indic).
 */
import { createIntl, createIntlCache, type FormatNumberOptions, type IntlShape } from '@formatjs/intl';
import { createContext, useContext, useMemo, type ReactNode } from 'react';

import ar from '../messages/ar.json';
import en from '../messages/en.json';

export type Locale = 'en' | 'ar';
export type Digits = 'latn' | 'arab';
export type MessageKey = keyof typeof en;
export type MessageValues = Record<string, string | number | Date>;

export const CATALOGS: Record<Locale, Record<MessageKey, string>> = { en, ar };
export const LOCALES: readonly Locale[] = ['en', 'ar'];

export function directionFor(locale: Locale): 'ltr' | 'rtl' {
  return locale === 'ar' ? 'rtl' : 'ltr';
}

/** Arabic UI defaults to Arabic-Indic digits; users may choose Western digits (DESIGN_SYSTEM §10). */
export function defaultDigits(locale: Locale): Digits {
  return locale === 'ar' ? 'arab' : 'latn';
}

const cache = createIntlCache();

export function makeIntl(locale: Locale, digits: Digits = defaultDigits(locale)): IntlShape<string> {
  const tag = locale === 'ar' ? `ar-EG-u-nu-${digits}` : `en-GB-u-nu-${digits}`;
  return createIntl({ locale: tag, defaultLocale: 'en-GB', messages: CATALOGS[locale] }, cache);
}

export interface Formatters {
  locale: Locale;
  dir: 'ltr' | 'rtl';
  t: (key: MessageKey, values?: MessageValues) => string;
  number: (value: number, options?: FormatNumberOptions) => string;
  /** Money in minor units, always with its currency (API_SPECIFICATION §3). */
  money: (amountMinor: number, currency: string) => string;
  date: (value: Date | string, options?: Intl.DateTimeFormatOptions) => string;
}

export function makeFormatters(locale: Locale, digits?: Digits): Formatters {
  const intl = makeIntl(locale, digits);
  return {
    locale,
    dir: directionFor(locale),
    t: (key, values) => intl.formatMessage({ id: key }, values) as string,
    number: (value, options) => intl.formatNumber(value, options),
    money: (amountMinor, currency) => {
      const fractionDigits =
        new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits ?? 2;
      return intl.formatNumber(amountMinor / 10 ** fractionDigits, { style: 'currency', currency });
    },
    date: (value, options = { dateStyle: 'medium' }) =>
      intl.formatDate(typeof value === 'string' ? new Date(value) : value, options),
  };
}

const I18nContext = createContext<Formatters | null>(null);

export function I18nProvider({ locale, digits, children }: { locale: Locale; digits?: Digits; children: ReactNode }) {
  const value = useMemo(() => makeFormatters(locale, digits), [locale, digits]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): Formatters {
  const value = useContext(I18nContext);
  if (!value) throw new Error('useI18n must be used inside <I18nProvider>');
  return value;
}
