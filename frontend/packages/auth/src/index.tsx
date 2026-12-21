/**
 * Session and identity for the single-page apps (FRONTEND_ARCHITECTURE §5, §6).
 *
 * The server is authoritative: GET /me says who is signed in, which organization the session is bound to, and the
 * capabilities already resolved by the policy module. The UI only uses them to show or hide affordances.
 */
import { $api, allauth, api, pendingFlow, ProblemError, type Schemas } from '@northstar/api-client';
import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

export type Me = Schemas['MeOut'];

export type AuthState = { status: 'loading' } | { status: 'signed-out' } | { status: 'signed-in'; me: Me };

export interface AuthApi {
  state: AuthState;
  refresh: () => Promise<void>;
  /** Returns 'done', 'unavailable' (the server could not be reached or failed) or an allauth error code. */
  signIn: (email: string, password: string) => Promise<'done' | string>;
  signOut: () => Promise<void>;
  switchOrganization: (organizationId: string) => Promise<void>;
  can: (permission: string) => boolean;
  /** Whether the organization's plan includes an optional feature ('ai', 'portal'); the API refuses it otherwise. */
  has: (feature: string) => boolean;
}

const AuthContext = createContext<AuthApi | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [csrfReady, setCsrfReady] = useState(false);
  useEffect(() => {
    // allauth's browser endpoints set the CSRF cookie; every unsafe call needs it.
    void allauth.session().finally(() => setCsrfReady(true));
  }, []);
  const me = $api.useQuery('get', '/api/v1/me', {}, { enabled: csrfReady, retry: false, staleTime: 60_000 });

  const state: AuthState = useMemo(() => {
    if (!csrfReady || me.isPending) return { status: 'loading' };
    if (me.data) return { status: 'signed-in', me: me.data };
    return { status: 'signed-out' };
  }, [csrfReady, me.isPending, me.data]);

  const reset = useCallback(async () => {
    // Server data is per organization and membership: never reuse it across sessions (FRONTEND_ARCHITECTURE §3).
    // resetQueries drops every cached result and refetches the active ones (including /me) before resolving.
    await queryClient.resetQueries();
  }, [queryClient]);

  const signIn = useCallback(
    async (email: string, password: string) => {
      let result;
      try {
        result = await allauth.login(email, password);
        if (result.status === 409) {
          // allauth refuses to sign in over a session that is still signed in (for example one left in the browser by
          // an earlier visit, or by the other app on the same host). End it, then sign in as the person who asked.
          await allauth.logout();
          result = await allauth.login(email, password);
        }
      } catch {
        return 'unavailable' as const; // no answer at all: the network, or the server is not running
      }
      // The server (or the proxy in front of it) failed: say so, not that the password is wrong.
      if (result.status >= 500) return 'unavailable' as const;
      if (result.status === 200) {
        await reset();
        return 'done' as const;
      }
      return result.errors?.[0]?.code ?? (pendingFlow(result) ? `flow.${pendingFlow(result)}` : 'unknown');
    },
    [reset],
  );

  const signOut = useCallback(async () => {
    await allauth.logout();
    await reset();
  }, [reset]);

  const switchOrganization = useCallback(
    async (organizationId: string) => {
      await api.POST('/api/v1/session/organization', { body: { organization_id: organizationId } });
      await reset();
    },
    [reset],
  );

  const can = useCallback(
    (permission: string) => state.status === 'signed-in' && (state.me.capabilities[permission]?.length ?? 0) > 0,
    [state],
  );
  const has = useCallback(
    (feature: string) => state.status === 'signed-in' && (state.me.features ?? []).includes(feature),
    [state],
  );

  const value = useMemo<AuthApi>(
    () => ({ state, refresh: reset, signIn, signOut, switchOrganization, can, has }),
    [state, reset, signIn, signOut, switchOrganization, can, has],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthApi {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside <AuthProvider>');
  return value;
}

/**
 * Runs a privileged action; when the server answers auth.step_up_required, asks for the password (the caller renders
 * the prompt), re-authenticates and retries once (N-23).
 */
export async function withStepUp<T>(action: () => Promise<T>, askPassword: () => Promise<string | null>): Promise<T> {
  try {
    return await action();
  } catch (error) {
    if (!(error instanceof ProblemError) || error.code !== 'auth.step_up_required') throw error;
    const password = await askPassword();
    if (password === null) throw error;
    const result = await allauth.reauthenticate(password);
    if (result.status !== 200) throw error;
    return action();
  }
}
