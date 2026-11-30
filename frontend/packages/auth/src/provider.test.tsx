import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { AuthProvider, useAuth } from './index';

function Probe() {
  const { state } = useAuth();
  return <p>{state.status}</p>;
}

function respond(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

afterEach(() => vi.unstubAllGlobals());

describe('AuthProvider', () => {
  it('settles to signed-out when /me answers 401', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request | string) => {
        const url = typeof input === 'string' ? input : input.url;
        if (url.includes('/_allauth/')) return respond(401, { status: 401, data: { flows: [] } });
        return respond(401, { code: 'auth.unauthenticated', title: 'Sign in' });
      }),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider>
          <Probe />
        </AuthProvider>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(screen.getByText('signed-out')).toBeTruthy(), { timeout: 3000 });
  });
});
