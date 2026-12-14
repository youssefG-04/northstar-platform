/**
 * The staff application shell (INFORMATION_ARCHITECTURE §1; DESIGN_SYSTEM §4, §11, §12): skip link, sticky header with
 * organization switcher, language, theme and account menus; sidebar at the logical start (a drawer below md).
 * Guards: signed in -> organization bound -> MFA enrolled when the role requires it.
 */
import { $api } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Drawer, Icon, Menu, type IconName } from '@northstar/ui';
import { Link, Outlet, useLocation, useNavigate } from '@tanstack/react-router';
import { useState } from 'react';

import { AiPanelProvider, AskAiButton } from '../app/ai';
import { usePreferences, type Theme } from '../app/preferences';
import { FullPageLoading, LanguageToggle, RedirectTo } from './layouts';

interface NavItem {
  to:
    | '/'
    | '/clients'
    | '/pipeline'
    | '/leads'
    | '/proposals'
    | '/agreements'
    | '/invoices'
    | '/projects'
    | '/tasks'
    | '/campaigns'
    | '/people'
    | '/approvals'
    | '/leave'
    | '/sales'
    | '/settings/sales'
    | '/settings/commercial'
    | '/settings/finance'
    | '/settings/structure'
    | '/settings/people'
    | '/settings/calendar'
    | '/settings/approvals'
    | '/settings/portal'
    | '/settings/ai'
    | '/settings/automations'
    | '/settings/admin'
    | '/settings/delivery'
    | '/settings/members'
    | '/calendar'
    | '/time'
    | '/schedule'
    | '/insights'
    | '/expenses';
  label: MessageKey;
  icon: IconName;
  permission?: string | string[]; // any of them
  feature?: 'ai' | 'portal'; // shown only when the plan includes it
  exact?: boolean;
}

const NAV: NavItem[] = [
  { to: '/', label: 'shell.nav.home', icon: 'home', exact: true },
  { to: '/approvals', label: 'shell.nav.approvals', icon: 'checkCircle' },
  {
    to: '/leave',
    label: 'shell.nav.leave',
    icon: 'calendar',
    permission: ['people.leave:request', 'people.leave:approve'],
  },
  {
    to: '/calendar',
    label: 'shell.nav.agenda',
    icon: 'calendarRange',
    permission: ['delivery.tasks:read', 'delivery.projects:read', 'people.leave:request', 'people.leave:approve'],
  },
  { to: '/tasks', label: 'shell.nav.tasks', icon: 'check', permission: 'delivery.tasks:read' },
  { to: '/time', label: 'shell.nav.time', icon: 'clock', permission: ['time:entry', 'time:read'] },
  { to: '/expenses', label: 'shell.nav.expenses', icon: 'receipt', permission: 'finance.expenses:read' },
  { to: '/schedule', label: 'shell.nav.schedule', icon: 'calendarClock', permission: 'resourcing.schedule:read' },
  {
    to: '/insights',
    label: 'shell.nav.insights',
    icon: 'chart',
    permission: [
      'finance.cost:read',
      'delivery.projects:read',
      'commercial.contracts:read',
      'resourcing.schedule:read',
    ],
  },
  { to: '/projects', label: 'shell.nav.projects', icon: 'briefcase', permission: 'delivery.projects:read' },
  { to: '/campaigns', label: 'shell.nav.campaigns', icon: 'globe', permission: 'delivery.projects:read' },
  { to: '/clients', label: 'shell.nav.clients', icon: 'building', permission: 'crm.companies:read' },
  { to: '/pipeline', label: 'shell.nav.pipeline', icon: 'kanban', permission: 'crm.pipeline:read' },
  { to: '/leads', label: 'shell.nav.leads', icon: 'target', permission: 'crm.pipeline:read' },
  { to: '/proposals', label: 'shell.nav.proposals', icon: 'fileText', permission: 'commercial.proposals:read' },
  { to: '/agreements', label: 'shell.nav.agreements', icon: 'fileSignature', permission: 'commercial.contracts:read' },
  { to: '/invoices', label: 'shell.nav.invoices', icon: 'receipt', permission: 'finance.invoices:read' },
  { to: '/people', label: 'shell.nav.people', icon: 'users', permission: 'people.profiles:read' },
  { to: '/sales', label: 'shell.nav.sales', icon: 'network', permission: 'sales.reports:read' },
  { to: '/settings/sales', label: 'shell.nav.salesSettings', icon: 'settings', permission: 'crm.settings:manage' },
  { to: '/settings/commercial', label: 'shell.nav.catalogue', icon: 'briefcase', permission: 'catalogue:read' },
  { to: '/settings/finance', label: 'shell.nav.finance', icon: 'settings', permission: 'finance.settings:manage' },
  { to: '/settings/structure', label: 'shell.nav.structure', icon: 'network', permission: 'people.structure:manage' },
  { to: '/settings/people', label: 'shell.nav.peopleSettings', icon: 'settings', permission: 'people.profiles:manage' },
  { to: '/settings/calendar', label: 'shell.nav.calendar', icon: 'settings', permission: 'org.settings:manage' },
  {
    to: '/settings/delivery',
    label: 'shell.nav.deliverySettings',
    icon: 'settings',
    permission: ['delivery.projects:manage', 'org.settings:manage'],
  },
  { to: '/settings/approvals', label: 'shell.nav.chains', icon: 'settings', permission: 'org.settings:manage' },
  {
    to: '/settings/portal',
    label: 'shell.nav.portal',
    icon: 'globe',
    permission: 'org.settings:manage',
    feature: 'portal',
  },
  { to: '/settings/ai', label: 'shell.nav.ai', icon: 'sparkles', permission: 'org.settings:manage', feature: 'ai' },
  { to: '/settings/automations', label: 'shell.nav.automations', icon: 'zap', permission: 'org.settings:manage' },
  { to: '/settings/admin', label: 'shell.nav.admin', icon: 'shield', permission: 'org.settings:manage' },
  { to: '/settings/members', label: 'shell.nav.members', icon: 'users', permission: 'iam.users:read', exact: true },
];

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useI18n();
  const { can, has } = useAuth();
  const shown = (item: NavItem) =>
    (!item.permission || [item.permission].flat().some((p) => can(p))) && (!item.feature || has(item.feature));
  return (
    <ul className="flex flex-col gap-1">
      {NAV.filter(shown).map((item) => (
        <li key={item.to}>
          <Link
            to={item.to}
            onClick={onNavigate}
            activeOptions={{ exact: item.exact ?? false }}
            activeProps={{ 'aria-current': 'page', className: 'bg-brand-subtle text-brand-text' }}
            inactiveProps={{ className: 'text-ink-secondary hover:bg-hover hover:text-ink' }}
            className="flex h-10 items-center gap-3 rounded-md px-3 font-medium"
          >
            <Icon name={item.icon} size={18} />
            {t(item.label)}
          </Link>
        </li>
      ))}
    </ul>
  );
}

function OrganizationSwitcher() {
  const { t } = useI18n();
  const { state, switchOrganization } = useAuth();
  const navigate = useNavigate();
  const organizations = $api.useQuery('get', '/api/v1/organizations');
  const current = state.status === 'signed-in' ? state.me.organization : null;
  return (
    <Menu
      label={t('shell.org.switch')}
      trigger={
        <Button variant="ghost" compact className="min-w-0 max-w-56">
          <span className="sr-only">{t('shell.org.switch')}: </span>
          <span dir="auto" className="truncate">
            {current?.name}
          </span>
          <Icon name="chevronDown" />
        </Button>
      }
      items={[
        ...(organizations.data ?? []).map((o) => ({
          key: o.organization_id,
          label: <bdi>{o.organization_name}</bdi>,
          checked: o.organization_id === current?.id,
          onSelect: () => void switchOrganization(o.organization_id),
        })),
        { key: 'create', label: t('shell.org.create'), onSelect: () => void navigate({ to: '/organizations' }) },
      ]}
    />
  );
}

function ThemeMenu() {
  const { t } = useI18n();
  const { theme, setTheme } = usePreferences();
  const options: { value: Theme; label: MessageKey; icon: IconName }[] = [
    { value: 'light', label: 'shell.theme.light', icon: 'sun' },
    { value: 'dark', label: 'shell.theme.dark', icon: 'moon' },
    { value: 'system', label: 'shell.theme.system', icon: 'monitor' },
  ];
  const active = options.find((o) => o.value === theme) ?? {
    value: 'system',
    label: 'shell.theme.system',
    icon: 'monitor',
  };
  return (
    <Menu
      label={t('shell.theme')}
      trigger={
        <Button variant="ghost" compact aria-label={`${t('shell.theme')}: ${t(active.label)}`}>
          <Icon name={active.icon} size={18} />
        </Button>
      }
      items={options.map((o) => ({
        key: o.value,
        checked: o.value === theme,
        label: (
          <>
            <Icon name={o.icon} />
            {t(o.label)}
          </>
        ),
        onSelect: () => setTheme(o.value),
      }))}
    />
  );
}

function AccountMenu({ email }: { email: string }) {
  const { t } = useI18n();
  const { signOut } = useAuth();
  const navigate = useNavigate();
  return (
    <Menu
      label={t('shell.user.menu')}
      trigger={
        <Button variant="ghost" compact aria-label={t('shell.user.menu')}>
          <span
            className="flex size-7 items-center justify-center rounded-full bg-brand-subtle text-sm font-semibold text-brand-text"
            aria-hidden="true"
          >
            {email.slice(0, 1).toUpperCase()}
          </span>
        </Button>
      }
      items={[
        { key: 'email', label: <bdi className="text-ink-muted">{email}</bdi>, onSelect: () => undefined },
        {
          key: 'security',
          label: t('shell.user.security'),
          onSelect: () => void navigate({ to: '/account/security' }),
        },
        {
          key: 'signout',
          label: (
            <>
              <Icon name="signOut" />
              {t('shell.user.signOut')}
            </>
          ),
          onSelect: () =>
            void signOut().then(() => navigate({ to: '/account/login', search: { redirect: undefined } })),
        },
      ]}
    />
  );
}

/** SOD-7: a Northstar operator's support session says, on every page, that it is read-only and when it ends. */
function SupportBanner({ endsAt }: { endsAt: string | null | undefined }) {
  const { t, date } = useI18n();
  return (
    <p
      role="status"
      className="mb-4 flex items-start gap-2 rounded-md border border-warning-border bg-warning-bg px-3 py-2 text-sm text-ink"
    >
      <Icon name="alert" size={16} className="mt-0.5 shrink-0 text-warning" />
      <span>
        {endsAt
          ? t('shell.support', { date: date(endsAt, { dateStyle: 'medium', timeStyle: 'short' }) })
          : t('shell.support.ended')}
      </span>
    </p>
  );
}

export function AppShell() {
  const { t } = useI18n();
  const { state } = useAuth();
  const location = useLocation();
  const [drawer, setDrawer] = useState(false);

  if (state.status === 'loading') return <FullPageLoading />;
  if (state.status === 'signed-out') return <RedirectTo to="/account/login" returnTo={location.href} />;
  if (!state.me.organization) return <RedirectTo to="/organizations" />;
  if (state.me.mfa_required) return <RedirectTo to="/account/security" />;

  return (
    <AiPanelProvider>
      <div className="min-h-dvh bg-page text-ink">
        <a
          href="#main"
          className="sr-only z-50 rounded-md bg-brand px-4 py-2 text-on-brand focus:not-sr-only focus:fixed focus:start-4 focus:top-2"
        >
          {t('shell.skipToContent')}
        </a>
        <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-line bg-surface px-3 sm:px-4">
          <Button
            variant="ghost"
            compact
            className="md:hidden"
            aria-label={t('shell.menu.open')}
            onClick={() => setDrawer(true)}
          >
            <Icon name="menu" size={20} />
          </Button>
          <span className="hidden text-heading-sm font-semibold sm:block">{t('app.name')}</span>
          <span className="hidden h-6 border-s border-line sm:block" aria-hidden="true" />
          <div className="flex min-w-0 flex-1">
            <OrganizationSwitcher />
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <AskAiButton />
            <LanguageToggle save />
            <ThemeMenu />
            <AccountMenu email={state.me.identity.email} />
          </div>
        </header>
        <div className="flex">
          {/* The column spans the page height (background and border); the navigation inside stays in view. */}
          <div className="hidden w-60 shrink-0 border-e border-line bg-surface md:block">
            <nav
              aria-label={t('shell.nav.label')}
              className="sticky top-14 h-[calc(100dvh-3.5rem)] overflow-y-auto p-3"
            >
              <Navigation />
            </nav>
          </div>
          <Drawer open={drawer} onOpenChange={setDrawer} title={t('shell.nav.label')}>
            <nav aria-label={t('shell.nav.label')} className="-mx-1 min-h-0 flex-1 overflow-y-auto px-1">
              <Navigation onNavigate={() => setDrawer(false)} />
            </nav>
          </Drawer>
          <main id="main" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8">
            {state.me.membership?.type === 'support' ? <SupportBanner endsAt={state.me.support_ends_at} /> : null}
            <Outlet />
          </main>
        </div>
      </div>
    </AiPanelProvider>
  );
}
