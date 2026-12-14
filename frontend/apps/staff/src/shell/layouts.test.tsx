import { TestI18nProvider as I18nProvider } from '@northstar/i18n/testing';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PreferencesProvider } from '../app/preferences';
import { LanguageToggle } from './layouts';

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
});

function toggle(save: boolean) {
  const fetchMock = vi.fn(async () => new Response('{}', { status: 200 }));
  vi.stubGlobal('fetch', fetchMock);
  render(
    <I18nProvider locale="en">
      <PreferencesProvider>
        <LanguageToggle save={save} />
      </PreferencesProvider>
    </I18nProvider>,
  );
  fireEvent.click(screen.getByRole('button'));
  return fetchMock;
}

describe('the language switch', () => {
  it('signed in, keeps the language as the person’s, for their e-mails', async () => {
    const fetchMock = toggle(true);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    const [request] = fetchMock.mock.calls[0] as unknown as [Request];
    expect(request.url).toContain('/api/v1/me/locale');
    expect(request.method).toBe('PUT');
    expect(await request.json()).toEqual({ locale: 'ar' });
    expect(localStorage.getItem('ns.locale')).toBe('ar');
  });

  it('signed out, only changes the page', () => {
    const fetchMock = toggle(false);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(localStorage.getItem('ns.locale')).toBe('ar');
  });
});
