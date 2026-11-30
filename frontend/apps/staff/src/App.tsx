import { useEffect, useState } from 'react';
import { directionFor, type Locale } from '@northstar/ui';

const TITLE: Record<Locale, string> = { en: 'Northstar', ar: 'نورث ستار' };

/** Placeholder shell for slice S0.1; the real application shell is built in S0.5 (FRONTEND_ARCHITECTURE). */
export function App({ initialLocale = 'en' }: { initialLocale?: Locale }) {
  const [locale, setLocale] = useState<Locale>(initialLocale);
  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = directionFor(locale);
  }, [locale]);
  return (
    <main>
      <h1>{TITLE[locale]}</h1>
      <button type="button" onClick={() => setLocale(locale === 'en' ? 'ar' : 'en')}>
        {locale === 'en' ? 'العربية' : 'English'}
      </button>
    </main>
  );
}
