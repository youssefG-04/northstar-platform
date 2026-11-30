/** Per-viewer UI preferences (locale, theme). Stored in localStorage only as a convenience (FRONTEND_ARCHITECTURE §12). */
import { directionFor, type Locale } from '@northstar/i18n';
import { setRequestLanguage } from '@northstar/api-client';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

export type Theme = 'light' | 'dark' | 'system';

function read<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const value = localStorage.getItem(key);
    return value && (allowed as readonly string[]).includes(value) ? (value as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* private mode: preference lasts for this page only */
  }
}

interface Preferences {
  locale: Locale;
  setLocale: (locale: Locale) => void;
  theme: Theme;
  setTheme: (theme: Theme) => void;
}

const PreferencesContext = createContext<Preferences | null>(null);

export function PreferencesProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => read('ns.locale', ['en', 'ar'], 'en'));
  const [theme, setThemeState] = useState<Theme>(() => read('ns.theme', ['light', 'dark', 'system'], 'system'));

  useEffect(() => {
    const root = document.documentElement;
    root.lang = locale;
    root.dir = directionFor(locale);
    setRequestLanguage(locale);
  }, [locale]);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'system') root.removeAttribute('data-theme');
    else root.setAttribute('data-theme', theme);
  }, [theme]);

  const value = useMemo<Preferences>(
    () => ({
      locale,
      setLocale: (next) => {
        write('ns.locale', next);
        setLocaleState(next);
      },
      theme,
      setTheme: (next) => {
        write('ns.theme', next);
        setThemeState(next);
      },
    }),
    [locale, theme],
  );
  return <PreferencesContext.Provider value={value}>{children}</PreferencesContext.Provider>;
}

export function usePreferences(): Preferences {
  const value = useContext(PreferencesContext);
  if (!value) throw new Error('usePreferences must be used inside <PreferencesProvider>');
  return value;
}
