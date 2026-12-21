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

  it('signs in over a session left signed in: ends it, then signs in again', async () => {
    const calls: string[] = [];
    let signedIn = true;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request | string) => {
        const request = typeof input === 'string' ? new Request(input) : input;
        const path = new URL(request.url).pathname;
        if (path.endsWith('/auth/login')) {
          calls.push('login');
          if (signedIn) return respond(409, { status: 409 });
          signedIn = true;
          return respond(200, { status: 200, data: {}, meta: { is_authenticated: true } });
        }
        if (path.endsWith('/auth/session') && request.method === 'DELETE') {
          calls.push('logout');
          signedIn = false;
          return respond(401, { status: 401, data: { flows: [] } });
        }
        if (path.includes('/_allauth/')) return respond(200, { status: 200, data: {} });
        return respond(401, { code: 'auth.unauthenticated', title: 'Sign in' });
      }),
    );
    let result: string | undefined;
    function SignIn() {
      const { signIn } = useAuth();
      return <button onClick={() => void signIn('a@example.test', 'pw').then((r) => (result = r))}>go</button>;
    }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider>
          <SignIn />
        </AuthProvider>
      </QueryClientProvider>,
    );
    screen.getByText('go').click();
    await waitFor(() => expect(result).toBe('done'), { timeout: 3000 });
    expect(calls).toEqual(['login', 'logout', 'login']);
  });

  it('says the server is unavailable when it fails, instead of blaming the password', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: Request | string) => {
        const request = typeof input === 'string' ? new Request(input) : input;
        const path = new URL(request.url).pathname;
        if (path.endsWith('/auth/login')) return new Response('Bad Gateway', { status: 502 });
        if (path.includes('/_allauth/')) return respond(200, { status: 200, data: {} });
        return respond(401, { code: 'auth.unauthenticated', title: 'Sign in' });
      }),
    );
    let result: string | undefined;
    function SignIn() {
      const { signIn } = useAuth();
      return <button onClick={() => void signIn('a@example.test', 'pw').then((r) => (result = r))}>try</button>;
    }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <AuthProvider>
          <SignIn />
        </AuthProvider>
      </QueryClientProvider>,
    );
    screen.getByText('try').click();
    await waitFor(() => expect(result).toBe('unavailable'), { timeout: 3000 });
  });
});
