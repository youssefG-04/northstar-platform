/**
 * S1.13 part 5d: what the apps say, in the language a journey runs in. The journeys read their buttons, labels and
 * messages from the apps' own catalogues, so one test runs in English and in Arabic (G-REL-1), and a text changed in
 * the catalogue changes in the test too. Numbers are written as the apps write them (`@northstar/i18n` core).
 */
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export type Locale = 'en' | 'ar';
type Catalog = Record<string, string>;

const FRONTEND = join(dirname(fileURLToPath(import.meta.url)), '..', '..');
const read = (path: string): Catalog => JSON.parse(readFileSync(join(FRONTEND, path), 'utf8')) as Catalog;
const CATALOGS: Record<'staff' | 'portal', Record<Locale, Catalog>> = {
  staff: { en: read('packages/i18n/messages/en.json'), ar: read('packages/i18n/messages/ar.json') },
  portal: { en: read('apps/portal/src/messages/en.json'), ar: read('apps/portal/src/messages/ar.json') },
};

/** The app's text for `key`, with `{name}` and `{name, number}` values filled in. A plural, a select or a date is
 * refused: match it with a pattern instead. */
export function text(
  locale: Locale,
  key: string,
  values: Record<string, string | number> = {},
  app: 'staff' | 'portal' = 'staff',
): string {
  const message = CATALOGS[app][locale][key];
  if (message === undefined) throw new Error(`no ${locale} text for ${key} in the ${app} catalogue`);
  if (/\{\s*\w+\s*,(?!\s*number\s*\})/.test(message))
    throw new Error(`${key} is a plural, a select or a date: match it with a pattern`);
  return message.replace(/\{\s*(\w+)\s*(?:,\s*number\s*)?\}/g, (_, name: string) => {
    const value = values[name];
    if (value === undefined) throw new Error(`${key} needs {${name}}`);
    return typeof value === 'number' ? number(locale, value) : value;
  });
}

/** `text` for the client portal's catalogue. */
export const portalText = (locale: Locale, key: string, values: Record<string, string | number> = {}): string =>
  text(locale, key, values, 'portal');

const tag = (locale: Locale): string => (locale === 'ar' ? 'ar-EG-u-nu-arab' : 'en-GB-u-nu-latn');

/** A number as the apps write it: Arabic-Indic digits in Arabic. */
export function number(locale: Locale, value: number, options: Intl.NumberFormatOptions = {}): string {
  return new Intl.NumberFormat(tag(locale), options).format(value);
}

/** An amount with two decimals, as on invoices and proposals (without the currency). */
export const amount = (locale: Locale, value: number): string =>
  number(locale, value, { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** A figure such as "44:00" or "1:30" in the language's digits. */
export const digits = (locale: Locale, figure: string): string =>
  locale === 'ar' ? figure.replace(/[0-9]/g, (d) => '٠١٢٣٤٥٦٧٨٩'.charAt(Number(d))) : figure;

/** `s` matched literally in a pattern. */
export const escape = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

/** The app's text for `key` as a pattern: the values given are filled in, any other becomes "anything" (a date, a
 * week). Plurals and selects are refused, as in `text`. */
export function pattern(locale: Locale, key: string, values: Record<string, string | number> = {}): RegExp {
  const message = CATALOGS.staff[locale][key];
  if (message === undefined) throw new Error(`no ${locale} text for ${key}`);
  if (/\{\s*\w+\s*,\s*(plural|select|selectordinal)/.test(message))
    throw new Error(`${key} is a plural or a select: match it another way`);
  const parts = message.split(/(\{\s*\w+\s*(?:,[^}]*)?\})/);
  return new RegExp(
    parts
      .map((part) => {
        const name = /^\{\s*(\w+)/.exec(part)?.[1];
        if (!name) return escape(part);
        const value = values[name];
        if (value === undefined) return '.+?';
        return escape(typeof value === 'number' ? number(locale, value) : value);
      })
      .join(''),
  );
}

/** A date as the apps write it (`@northstar/i18n` core `date`), e.g. `{ month: 'long', year: 'numeric' }`. */
export const date = (locale: Locale, iso: string, options: Intl.DateTimeFormatOptions): string =>
  new Intl.DateTimeFormat(tag(locale), options).format(new Date(iso));

/** An amount in minor units with its currency, as the apps write it (`@northstar/i18n` core `money`). */
export function money(locale: Locale, amountMinor: number, currency = 'EGP'): string {
  const fractionDigits =
    new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits ?? 2;
  return new Intl.NumberFormat(tag(locale), { style: 'currency', currency }).format(amountMinor / 10 ** fractionDigits);
}

/** One branch of a plural's text, e.g. the "none" branch (`=0` or Arabic's `zero`), with `#` left as it is. */
export function branch(locale: Locale, key: string, selectors: readonly string[]): string {
  const message = CATALOGS.staff[locale][key];
  if (message === undefined) throw new Error(`no ${locale} text for ${key}`);
  for (const selector of selectors) {
    const found = new RegExp(`(?:^|[\\s,])${escape(selector)}\\s*\\{([^{}]*)\\}`).exec(message);
    if (found?.[1] !== undefined) return found[1];
  }
  throw new Error(`${key} has none of ${selectors.join(', ')}`);
}
