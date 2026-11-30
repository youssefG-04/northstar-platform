import { I18nProvider, type Locale } from '@northstar/i18n';
import { render, type RenderResult } from '@testing-library/react';
import axe from 'axe-core';
import type { ReactElement } from 'react';

/** Renders inside the i18n provider with <html lang dir> set, as the app shell does. */
export function renderIn(locale: Locale, ui: ReactElement): RenderResult {
  document.documentElement.lang = locale;
  document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr';
  return render(<I18nProvider locale={locale}>{ui}</I18nProvider>);
}

/** axe in jsdom; colour contrast needs real layout and is checked in Playwright and by check-contrast.mjs. */
export async function axeViolations(container: Element): Promise<string[]> {
  const result = await axe.run(container, {
    rules: { 'color-contrast': { enabled: false }, region: { enabled: false } },
  });
  return result.violations.map((v) => `${v.id}: ${v.help}`);
}
