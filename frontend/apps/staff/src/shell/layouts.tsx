import { api } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, LoadingState } from '@northstar/ui';
import { Outlet, useLocation, useNavigate } from '@tanstack/react-router';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { usePreferences } from '../app/preferences';

/** Switches the language. Signed in (`save`), it is also kept as the person's language, which their e-mails and
 * notifications use (as in the client portal). */
function LanguageToggle({ save = false }: { save?: boolean }) {
  const { t } = useI18n();
  const { locale, setLocale } = usePreferences();
  const next = locale === 'en' ? 'ar' : 'en';
  return (
    <Button
      variant="ghost"
      compact
      lang={next}
      onClick={() => {
        setLocale(next);
        if (save) void api.PUT('/api/v1/me/locale', { body: { locale: next } }).catch(() => undefined);
      }}
    >
      {t('shell.language.switchTo')}
    </Button>
  );
}

/** Centered card for the signed-out flows (login, sign-up, reset, verification). */
export function PublicLayout() {
  const { t } = useI18n();
  return (
    <div className="flex min-h-dvh flex-col bg-page">
      <header className="flex h-14 items-center justify-between px-4">
        <span className="text-heading-sm font-semibold text-ink">{t('app.name')}</span>
        <LanguageToggle />
      </header>
      <main id="main" className="flex flex-1 items-start justify-center px-4 py-8 sm:items-center">
        <div className="w-full max-w-md rounded-lg border border-line bg-surface p-6 shadow-1 sm:p-8">
          <Outlet />
        </div>
      </main>
    </div>
  );
}

export function FullPageLoading() {
  return (
    <main id="main" className="min-h-dvh bg-page">
      <LoadingState />
    </main>
  );
}

type Target = '/account/login' | '/organizations' | '/account/security';

/**
 * Navigates exactly once, to the target captured at mount, and shows the loading state meanwhile.
 *
 * Why not the router's <Navigate>: it navigates again whenever its props change identity. And the guarding page stays
 * mounted while the router already reports the NEW location, so a return address read during the navigation becomes
 * "/account/login?redirect=..." and nests itself forever (found by the e2e suite in S0.5).
 */
export function RedirectTo({ to, returnTo }: { to: Target; returnTo?: string }) {
  const navigate = useNavigate();
  const [target] = useState(() => ({ to, returnTo: returnTo?.startsWith('/account/') ? undefined : returnTo }));
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    if (target.to === '/account/login')
      void navigate({ to: target.to, search: { redirect: target.returnTo }, replace: true });
    else void navigate({ to: target.to, replace: true });
  }, [navigate, target]);
  return <FullPageLoading />;
}

/** Requires a signed-in identity; organization and MFA are not required yet (choosing one, enrolling MFA). */
export function RequireSignedIn({ children }: { children: ReactNode }) {
  const { state } = useAuth();
  const location = useLocation();
  if (state.status === 'loading') return <FullPageLoading />;
  if (state.status === 'signed-out') return <RedirectTo to="/account/login" returnTo={location.href} />;
  return <>{children}</>;
}

export { LanguageToggle };
