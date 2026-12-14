import { AuthProvider } from '@northstar/auth';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { createMemoryHistory, createRouter, RouterProvider } from '@tanstack/react-router';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { PortalI18n } from './i18n';
import { PreferencesProvider } from './preferences';
import { router as appRouter } from './router';

function respond(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function me(type: 'client' | 'employee') {
  return {
    identity: { id: 'i', email: 'client@example.com', name: 'Client', locale: 'en', mfa_enabled: false },
    organization: { id: 'o', name: 'Nile Creative', slug: 'nile' },
    membership: { id: 'm', type, role: type === 'client' ? 'client_user' : 'owner', status: 'active' },
    capabilities: {},
    mfa_required: false,
  };
}

const HOME = {
  accent_dark: '',
  accent_light: '',
  agency_name: 'Nile Creative',
  client_name_ar: '',
  client_name_en: 'Acme',
  has_logo: false,
  owed: [],
  waiting: [],
};

function renderAt(path: string, locale: 'en' | 'ar' = 'en') {
  const router = createRouter({
    routeTree: appRouter.routeTree,
    history: createMemoryHistory({ initialEntries: [path] }),
  });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PreferencesProvider>
        <PortalI18n locale={locale}>
          <AuthProvider>
            <RouterProvider router={router} />
          </AuthProvider>
        </PortalI18n>
      </PreferencesProvider>
    </QueryClientProvider>,
  );
  return router;
}

afterEach(() => vi.unstubAllGlobals());

describe('portal guards', () => {
  it('sends a signed-out visitor to sign-in, remembering where they were going', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => respond(401, { status: 401, code: 'auth.unauthenticated' })),
    );
    const router = renderAt('/invoices');
    expect(await screen.findByRole('heading', { name: 'Sign in to your portal' })).toBeTruthy();
    await waitFor(() => expect(router.state.location.search).toEqual({ redirect: '/invoices' }));
  });

  it('refuses the agency team: the portal is for clients only', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request) =>
        input.url.endsWith('/api/v1/me') ? respond(200, me('employee')) : respond(403, { status: 403 }),
      ),
    );
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'This is the client portal' })).toBeTruthy();
  });

  it("shows a client what waits for them, in the agency's portal", async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request) => {
        if (input.url.endsWith('/api/v1/me')) return respond(200, me('client'));
        if (input.url.endsWith('/api/v1/portal/home')) return respond(200, HOME);
        return respond(404, { status: 404 });
      }),
    );
    renderAt('/');
    expect(await screen.findByRole('heading', { name: 'Nothing waiting for you' })).toBeTruthy();
    expect(screen.getByText("You're all caught up.")).toBeTruthy();
  });

  it('writes what a change order includes in the reader’s digits', async () => {
    const approval = {
      item: {
        kind: 'change_order',
        id: 'c',
        version: 3,
        title: 'أربعة منشورات إضافية',
        number: 'LO-CO-2026-0001',
        status: 'open',
        due_on: null,
        currency: 'EGP',
        total_minor: 1_400_000,
        at: '2026-11-20T10:00:00Z',
      },
      message: '',
      from_name: 'لوتس للإبداع',
      decided_by_name: '',
      project_name: '',
      link: '',
      file_name: '',
      file_type: '',
      comments: [],
      lines: [{ description: 'تصميم منشورات التواصل', quantity: '4', total_minor: 1_400_000 }],
    };
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request) => {
        if (input.url.endsWith('/api/v1/me')) return respond(200, me('client'));
        if (input.url.endsWith('/api/v1/portal/approvals/change_order/c')) return respond(200, approval);
        return respond(404, { status: 404 });
      }),
    );
    renderAt('/approvals/change_order/c', 'ar');
    expect(await screen.findByRole('heading', { name: 'أربعة منشورات إضافية' })).toBeTruthy();
    expect(screen.getByText('× ٤')).toBeTruthy();
  });

  it('never redirects off the site after sign-in', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => respond(401, { status: 401 })),
    );
    const router = renderAt('/login?redirect=//evil.example');
    expect(await screen.findByRole('heading', { name: 'Sign in to your portal' })).toBeTruthy();
    expect(router.state.location.search).toEqual({ redirect: undefined });
  });
});
