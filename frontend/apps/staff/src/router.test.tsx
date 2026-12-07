import { AuthProvider } from '@northstar/auth';
import { TestI18nProvider as I18nProvider } from '@northstar/i18n/testing';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createMemoryHistory, createRouter, RouterProvider } from '@tanstack/react-router';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PreferencesProvider } from './app/preferences';
import { router as appRouter } from './router';

function respond(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function renderAt(path: string) {
  const router = createRouter({
    routeTree: appRouter.routeTree,
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <PreferencesProvider>
        <I18nProvider locale="en">
          <AuthProvider>
            <RouterProvider router={router} />
          </AuthProvider>
        </I18nProvider>
      </PreferencesProvider>
    </QueryClientProvider>,
  );
  return router;
}

afterEach(() => vi.unstubAllGlobals());

describe('guards', () => {
  it('sends a signed-out visitor to sign-in exactly once, remembering where they were going', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => respond(401, { status: 401, code: 'auth.unauthenticated' })),
    );
    const router = renderAt('/settings/members');
    expect(await screen.findByRole('heading', { name: 'Sign in to Northstar' })).toBeTruthy();
    // Regression (S0.5): the return address must not nest itself ("/account/login?redirect=/account/login...").
    await waitFor(() => expect(router.state.location.search).toEqual({ redirect: '/settings/members' }));
  });

  it('sends a signed-in identity without an organization to the organization picker', async () => {
    const me = {
      identity: { id: 'i', email: 'a@b.c', name: '', locale: 'en', mfa_enabled: false },
      organization: null,
      membership: null,
      capabilities: {},
      mfa_required: false,
    };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request) => {
        if (input.url.endsWith('/api/v1/me')) return respond(200, me);
        if (input.url.endsWith('/api/v1/organizations')) return respond(200, []);
        return respond(200, { status: 200 });
      }),
    );
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'Choose an organization' })).toBeTruthy();
  });
});
