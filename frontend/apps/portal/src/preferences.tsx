/**
 * Language and theme for this browser (the same keys as the staff app). Choosing a language also sets the language of
 * the client's e-mails, once signed in.
 */
import { api, setRequestLanguage } from '@northstar/api-client';
import { directionFor, type Locale } from '@northstar/i18n/core';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

function read<T extends string>(key: string, allowed: readonly T[]): T | null {
  try {
    const value = localStorage.getItem(key);
    return value && (allowed as readonly string[]).includes(value) ? (value as T) : null;
  } catch {
    return null;
  }
}

interface Preferences {
  locale: Locale;
  setLocale: (locale: Locale, signedIn: boolean) => void;
}

const Context = createContext<Preferences | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(
    () => read('ns.locale', ['en', 'ar']) ?? (navigator.language.startsWith('ar') ? 'ar' : 'en'),
  );
  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = directionFor(locale);
    setRequestLanguage(locale);
  }, [locale]);
  useEffect(() => {
    const theme = read('ns.theme', ['light', 'dark']);
    if (theme) document.documentElement.setAttribute('data-theme', theme);
  }, []);
  const value = useMemo<Preferences>(
    () => ({
      locale,
      setLocale: (next, signedIn) => {
        try {
          localStorage.setItem('ns.locale', next);
        } catch {
          /* private mode: this page only */
        }
        setLocaleState(next);
        if (signedIn) void api.PUT('/api/v1/me/locale', { body: { locale: next } }).catch(() => undefined);
      },
    }),
    [locale],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function usePreferences(): Preferences {
  const value = useContext(Context);
  if (!value) throw new Error('usePreferences must be used inside <PreferencesProvider>');
  return value;
}
