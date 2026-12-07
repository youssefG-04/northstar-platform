/** The portal's frame: the agency's logo and the client's name, the language switch, and three places. */
import { useAuth } from '@northstar/auth';
import { Button, LoadingState } from '@northstar/ui';
import { Link, Outlet, useLocation, useNavigate } from '@tanstack/react-router';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { useT } from './i18n';
import { usePreferences } from './preferences';
import { useBrand, useHome } from './shared';

export function LanguageToggle() {
  const { t } = useT();
  const { state } = useAuth();
  const { locale, setLocale } = usePreferences();
  const next = locale === 'en' ? 'ar' : 'en';
  return (
    <Button variant="ghost" compact lang={next} onClick={() => setLocale(next, state.status === 'signed-in')}>
      {t('language.switchTo')}
    </Button>
  );
}

function Loading() {
  return (
    <main id="main" className="min-h-dvh bg-page">
      <LoadingState />
    </main>
  );
}

/** Signed-out pages: a centered card. */
export function PublicLayout() {
  const { t } = useT();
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

/** Goes to sign-in once, remembering where the client was going. */
function ToLogin() {
  const navigate = useNavigate();
  const location = useLocation();
  const [redirect] = useState(() => location.href);
  const done = useRef(false);
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    void navigate({ to: '/login', search: { redirect }, replace: true });
  }, [navigate, redirect]);
  return <Loading />;
}

export function RequireClient({ children }: { children: ReactNode }) {
  const { t } = useT();
  const { state, signOut } = useAuth();
  if (state.status === 'loading') return <Loading />;
  if (state.status === 'signed-out') return <ToLogin />;
  if (state.me.membership?.type !== 'client') {
    return (
      <main id="main" className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-page p-6 text-center">
        <h1 className="text-heading-md font-semibold text-ink">{t('notClient.title')}</h1>
        <p className="max-w-prose text-ink-secondary">{t('notClient.body')}</p>
        <Button onClick={() => void signOut()}>{t('signOut')}</Button>
      </main>
    );
  }
  return <>{children}</>;
}

const PLACES = [
  { to: '/', key: 'nav.home' },
  { to: '/approvals', key: 'nav.approvals' },
  { to: '/invoices', key: 'nav.invoices' },
] as const;

export function PortalLayout() {
  const { t, locale } = useT();
  const { signOut } = useAuth();
  const home = useHome();
  useBrand(home.data);
  const client = home.data
    ? locale === 'ar'
      ? home.data.client_name_ar || home.data.client_name_en
      : home.data.client_name_en || home.data.client_name_ar
    : '';
  return (
    <div className="flex min-h-dvh flex-col bg-page">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-surface focus:p-2"
      >
        {t('skipToContent')}
      </a>
      <header className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-3xl items-center justify-between gap-3 px-4 py-3">
          <div className="flex min-w-0 items-center gap-3">
            {home.data?.has_logo ? (
              <img
                src="/api/v1/portal/logo"
                alt={home.data.agency_name}
                className="h-8 w-auto max-w-32 object-contain"
              />
            ) : (
              <span className="font-semibold text-ink">
                <bdi>{home.data?.agency_name}</bdi>
              </span>
            )}
            <span className="truncate text-ink-secondary">
              <bdi>{client}</bdi>
            </span>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <LanguageToggle />
            <Button variant="ghost" compact onClick={() => void signOut()}>
              {t('signOut')}
            </Button>
          </div>
        </div>
        <nav aria-label={t('nav.label')} className="mx-auto flex max-w-3xl gap-1 px-2">
          {PLACES.map((p) => (
            <Link
              key={p.to}
              to={p.to}
              activeOptions={{ exact: p.to === '/' }}
              className="border-b-2 border-transparent px-3 py-2 text-ink-secondary hover:text-ink data-[status=active]:border-brand data-[status=active]:font-semibold data-[status=active]:text-ink"
            >
              {t(p.key)}
            </Link>
          ))}
        </nav>
      </header>
      <main id="main" className="mx-auto w-full max-w-3xl flex-1 px-4 py-6">
        <Outlet />
      </main>
    </div>
  );
}
