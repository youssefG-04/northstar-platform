/**
 * Internationalization without a message catalogue of its own (ADR-0020; FRONTEND_ARCHITECTURE §8): ICU messages
 * through FormatJS, Arabic plural categories, and formatters that respect the digit preference (Western or
 * Arabic-Indic). Each app brings its catalogue, so the client portal never ships the staff app's strings (SOD-8).
 */
import { createIntl, createIntlCache, type FormatNumberOptions } from '@formatjs/intl';
import { createContext, useContext, useMemo, type ReactNode } from 'react';

export type Locale = 'en' | 'ar';
export type Digits = 'latn' | 'arab';
export type MessageValues = Record<string, string | number | Date>;
export type Catalogs<K extends string = string> = Record<Locale, Record<K, string>>;

export const LOCALES: readonly Locale[] = ['en', 'ar'];

export function directionFor(locale: Locale): 'ltr' | 'rtl' {
  return locale === 'ar' ? 'rtl' : 'ltr';
}

/** Arabic UI defaults to Arabic-Indic digits; users may choose Western digits (DESIGN_SYSTEM §10). */
export function defaultDigits(locale: Locale): Digits {
  return locale === 'ar' ? 'arab' : 'latn';
}

export interface Formatters<K extends string = string> {
  locale: Locale;
  dir: 'ltr' | 'rtl';
  t: (key: K, values?: MessageValues) => string;
  number: (value: number, options?: FormatNumberOptions) => string;
  /** Money in minor units, always with its currency (API_SPECIFICATION §3). */
  money: (amountMinor: number, currency: string) => string;
  date: (value: Date | string, options?: Intl.DateTimeFormatOptions) => string;
}

const cache = createIntlCache();

const SIMPLE = /\{\s*(\w+)\s*\}/g;
const FORMATTED = /\{\s*(\w+)\s*,/g;

/**
 * ICU writes a number given to a plain `{name}` as it is, in Western digits even in Arabic. Such a number is written
 * here as the language writes numbers (Arabic-Indic digits in Arabic); a value a plural, a select or a `{name, number}`
 * reads is left alone, as they need the number itself.
 */
export function localizedValues(
  message: string | undefined,
  values: MessageValues | undefined,
  format: (value: number) => string,
): MessageValues | undefined {
  if (!message || !values) return values;
  const formatted = new Set([...message.matchAll(FORMATTED)].map((m) => m[1]));
  let out = values;
  for (const [, name] of message.matchAll(SIMPLE)) {
    const value = name === undefined ? undefined : values[name];
    if (name !== undefined && typeof value === 'number' && !formatted.has(name))
      out = { ...out, [name]: format(value) };
  }
  return out;
}

export function formattersFor<K extends string>(
  catalogs: Catalogs<K>,
  locale: Locale,
  digits: Digits = defaultDigits(locale),
): Formatters<K> {
  const tag = locale === 'ar' ? `ar-EG-u-nu-${digits}` : `en-GB-u-nu-${digits}`;
  const intl = createIntl({ locale: tag, defaultLocale: 'en-GB', messages: catalogs[locale] }, cache);
  return {
    locale,
    dir: directionFor(locale),
    t: (key, values) =>
      intl.formatMessage(
        { id: key },
        localizedValues(catalogs[locale][key], values, (n) => intl.formatNumber(n)),
      ) as string,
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

export function CatalogProvider<K extends string>({
  catalogs,
  locale,
  digits,
  children,
}: {
  catalogs: Catalogs<K>;
  locale: Locale;
  digits?: Digits | undefined;
  children: ReactNode;
}) {
  const value = useMemo(() => formattersFor(catalogs, locale, digits) as Formatters, [catalogs, locale, digits]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

/** The formatters of the nearest provider, typed with the app's message keys. */
export function useFormatters<K extends string>(): Formatters<K> {
  const value = useContext(I18nContext);
  if (!value) throw new Error('useI18n must be used inside an i18n provider');
  return value as Formatters<K>;
}
