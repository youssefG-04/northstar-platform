/** Supported UI locales (ADR-0020). Arabic is right-to-left; everything else in scope is left-to-right. */
export type Locale = 'en' | 'ar';

export function directionFor(locale: Locale): 'ltr' | 'rtl' {
  return locale === 'ar' ? 'rtl' : 'ltr';
}
