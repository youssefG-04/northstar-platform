import { createRootRoute, createRoute, createRouter, lazyRouteComponent, Outlet } from '@tanstack/react-router';

import { AppShell } from './shell/AppShell';
import { PublicLayout, RequireSignedIn } from './shell/layouts';
import { AcceptInvitationPage, OrganizationsPage, SecurityPage } from './pages/account';
import { ForgotPasswordPage, LoginPage, MfaPage, ResetPasswordPage, SignupPage, VerifyEmailPage } from './pages/auth';
import { MembersPage } from './pages/work';

const redirectSearch = (search: Record<string, unknown>): { redirect?: string | undefined } => {
  const value = search.redirect;
  // Only same-app paths: never an open redirect.
  return {
    redirect: typeof value === 'string' && value.startsWith('/') && !value.startsWith('//') ? value : undefined,
  };
};

const root = createRootRoute({ component: Outlet });

// Signed-out flows. URLs match the backend's e-mail links (HEADLESS_FRONTEND_URLS).
const publicLayout = createRoute({ getParentRoute: () => root, id: 'public', component: PublicLayout });
const login = createRoute({
  getParentRoute: () => publicLayout,
  path: '/account/login',
  validateSearch: redirectSearch,
  component: LoginPage,
});
const mfa = createRoute({
  getParentRoute: () => publicLayout,
  path: '/account/mfa',
  validateSearch: redirectSearch,
  component: MfaPage,
});
const signup = createRoute({ getParentRoute: () => publicLayout, path: '/account/signup', component: SignupPage });
const verify = createRoute({
  getParentRoute: () => publicLayout,
  path: '/account/verify-email/$key',
  component: VerifyEmailPage,
});
const forgot = createRoute({
  getParentRoute: () => publicLayout,
  path: '/account/password/forgot',
  component: ForgotPasswordPage,
});
const reset = createRoute({
  getParentRoute: () => publicLayout,
  path: '/account/password/reset/$key',
  component: ResetPasswordPage,
});

// Signed in, no organization or MFA needed yet.
const signedIn = createRoute({
  getParentRoute: () => root,
  id: 'signed-in',
  component: () => (
    <RequireSignedIn>
      <PublicLayout />
    </RequireSignedIn>
  ),
});
const organizations = createRoute({
  getParentRoute: () => signedIn,
  path: '/organizations',
  component: OrganizationsPage,
});
const security = createRoute({ getParentRoute: () => signedIn, path: '/account/security', component: SecurityPage });
const invitation = createRoute({
  getParentRoute: () => signedIn,
  path: '/invitations/accept',
  validateSearch: (s: Record<string, unknown>) => ({ token: typeof s.token === 'string' ? s.token : undefined }),
  component: AcceptInvitationPage,
});

// The application: signed in, organization bound, MFA satisfied.
const app = createRoute({ getParentRoute: () => root, id: 'app', component: AppShell });
const HOME_VIEWS = ['owner', 'finance', 'operations', 'people', 'sales', 'account', 'project', 'member'] as const;
const HOME_PERIODS = ['this_month', 'last_month', 'this_quarter', 'last_quarter', 'this_year'] as const;
const HOME_COMPARES = ['previous', 'year', 'none'] as const;
const oneOf = <T extends string>(values: readonly T[], value: unknown): T | undefined =>
  values.find((v) => v === value);
const home = createRoute({
  getParentRoute: () => app,
  path: '/',
  validateSearch: (
    s: Record<string, unknown>,
  ): {
    view?: (typeof HOME_VIEWS)[number];
    period?: (typeof HOME_PERIODS)[number];
    compare?: (typeof HOME_COMPARES)[number];
  } => {
    const view = oneOf(HOME_VIEWS, s.view);
    const period = oneOf(HOME_PERIODS, s.period);
    const compare = oneOf(HOME_COMPARES, s.compare);
    return { ...(view ? { view } : {}), ...(period ? { period } : {}), ...(compare ? { compare } : {}) };
  },
  component: lazyRouteComponent(() => import('./pages/home/index'), 'RoleHomePage'),
});
const members = createRoute({ getParentRoute: () => app, path: '/settings/members', component: MembersPage });
// Feature modules load on first visit (route-level code splitting), so the shell stays within its bundle budget.
const LIFECYCLES = ['prospect', 'client', 'former'] as const;
const clients = createRoute({
  getParentRoute: () => app,
  path: '/clients',
  validateSearch: (
    s: Record<string, unknown>,
  ): { q?: string; lifecycle?: (typeof LIFECYCLES)[number]; team?: string } => {
    const lifecycle = LIFECYCLES.find((l) => l === s.lifecycle);
    const team = typeof s.team === 'string' && /^[0-9a-f-]{36}$/.test(s.team) ? s.team : undefined;
    return {
      ...(typeof s.q === 'string' && s.q ? { q: s.q } : {}),
      ...(lifecycle ? { lifecycle } : {}),
      ...(team ? { team } : {}),
    };
  },
  component: lazyRouteComponent(() => import('./pages/clients/index'), 'ClientsPage'),
});
const pipeline = createRoute({
  getParentRoute: () => app,
  path: '/pipeline',
  component: lazyRouteComponent(() => import('./pages/pipeline/board'), 'PipelinePage'),
});
const opportunity = createRoute({
  getParentRoute: () => app,
  path: '/opportunities/$opportunityId',
  component: lazyRouteComponent(() => import('./pages/pipeline/opportunity'), 'OpportunityPage'),
});
const leads = createRoute({
  getParentRoute: () => app,
  path: '/leads',
  component: lazyRouteComponent(() => import('./pages/pipeline/leads'), 'LeadsPage'),
});
const lead = createRoute({
  getParentRoute: () => app,
  path: '/leads/$leadId',
  component: lazyRouteComponent(() => import('./pages/pipeline/leads'), 'LeadPage'),
});
const salesSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/sales',
  component: lazyRouteComponent(() => import('./pages/settings/sales'), 'SalesSettingsPage'),
});
const sales = createRoute({
  getParentRoute: () => app,
  path: '/sales',
  component: lazyRouteComponent(() => import('./pages/sales/index'), 'SalesPage'),
});
const client = createRoute({
  getParentRoute: () => app,
  path: '/clients/$companyId',
  component: lazyRouteComponent(() => import('./pages/clients/record'), 'ClientPage'),
});

const proposals = createRoute({
  getParentRoute: () => app,
  path: '/proposals',
  component: lazyRouteComponent(() => import('./pages/commercial/proposals'), 'ProposalsPage'),
});
const proposal = createRoute({
  getParentRoute: () => app,
  path: '/proposals/$proposalId',
  component: lazyRouteComponent(() => import('./pages/commercial/proposals'), 'ProposalPage'),
});
const agreements = createRoute({
  getParentRoute: () => app,
  path: '/agreements',
  component: lazyRouteComponent(() => import('./pages/commercial/agreements'), 'AgreementsPage'),
});
const agreement = createRoute({
  getParentRoute: () => app,
  path: '/agreements/$agreementId',
  component: lazyRouteComponent(() => import('./pages/commercial/agreements'), 'AgreementPage'),
});
const invoices = createRoute({
  getParentRoute: () => app,
  path: '/invoices',
  component: lazyRouteComponent(() => import('./pages/billing/index'), 'InvoicesPage'),
});
const invoice = createRoute({
  getParentRoute: () => app,
  path: '/invoices/$invoiceId',
  component: lazyRouteComponent(() => import('./pages/billing/invoice'), 'InvoicePage'),
});
const payments = createRoute({
  getParentRoute: () => app,
  path: '/payments',
  component: lazyRouteComponent(() => import('./pages/billing/payments'), 'PaymentsPage'),
});
const invoiceRun = createRoute({
  getParentRoute: () => app,
  path: '/invoice-runs/$runId',
  component: lazyRouteComponent(() => import('./pages/billing/run'), 'InvoiceRunPage'),
});
const commercialSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/commercial',
  component: lazyRouteComponent(() => import('./pages/settings/commercial'), 'CommercialSettingsPage'),
});
const financeSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/finance',
  component: lazyRouteComponent(() => import('./pages/settings/commercial'), 'FinanceSettingsPage'),
});
const peopleDirectory = createRoute({
  getParentRoute: () => app,
  path: '/people',
  component: lazyRouteComponent(() => import('./pages/people/index'), 'PeoplePage'),
});
const person = createRoute({
  getParentRoute: () => app,
  path: '/people/$membershipId',
  component: lazyRouteComponent(() => import('./pages/people/index'), 'PersonPage'),
});
const structureSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/structure',
  component: lazyRouteComponent(() => import('./pages/settings/people'), 'StructureSettingsPage'),
});
const peopleSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/people',
  component: lazyRouteComponent(() => import('./pages/settings/people'), 'PeopleSettingsPage'),
});
const calendarSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/calendar',
  component: lazyRouteComponent(() => import('./pages/settings/people'), 'CalendarSettingsPage'),
});
const approvalsInbox = createRoute({
  getParentRoute: () => app,
  path: '/approvals',
  component: lazyRouteComponent(() => import('./pages/approvals/index'), 'ApprovalsPage'),
});
const leavePage = createRoute({
  getParentRoute: () => app,
  path: '/leave',
  validateSearch: (s: Record<string, unknown>): { request?: string } =>
    typeof s.request === 'string' && /^[0-9a-f-]{36}$/.test(s.request) ? { request: s.request } : {},
  component: lazyRouteComponent(() => import('./pages/leave/index'), 'LeavePage'),
});
const timePage = createRoute({
  getParentRoute: () => app,
  path: '/time',
  validateSearch: (s: Record<string, unknown>): { date?: string; timesheet?: string; view?: 'team' } => ({
    ...(typeof s.date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s.date) ? { date: s.date } : {}),
    ...(typeof s.timesheet === 'string' && /^[0-9a-f-]{36}$/.test(s.timesheet) ? { timesheet: s.timesheet } : {}),
    ...(s.view === 'team' ? { view: 'team' as const } : {}),
  }),
  component: lazyRouteComponent(() => import('./pages/time/index'), 'TimePage'),
});
const expensesPage = createRoute({
  getParentRoute: () => app,
  path: '/expenses',
  validateSearch: (s: Record<string, unknown>): { expense?: string } =>
    typeof s.expense === 'string' && /^[0-9a-f-]{36}$/.test(s.expense) ? { expense: s.expense } : {},
  component: lazyRouteComponent(() => import('./pages/expenses/index'), 'ExpensesPage'),
});
const insightsPage = createRoute({
  getParentRoute: () => app,
  path: '/insights',
  validateSearch: (s: Record<string, unknown>): { view?: 'profitability' | 'burn' | 'utilization' } =>
    s.view === 'profitability' || s.view === 'burn' || s.view === 'utilization' ? { view: s.view } : {},
  component: lazyRouteComponent(() => import('./pages/insights/index'), 'InsightsPage'),
});
const schedulePage = createRoute({
  getParentRoute: () => app,
  path: '/schedule',
  validateSearch: (s: Record<string, unknown>): { from?: string } =>
    typeof s.from === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(s.from) ? { from: s.from } : {},
  component: lazyRouteComponent(() => import('./pages/schedule/index'), 'SchedulePage'),
});
const calendar = createRoute({
  getParentRoute: () => app,
  path: '/calendar',
  component: lazyRouteComponent(() => import('./pages/calendar/index'), 'CalendarPage'),
});
const approvalSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/approvals',
  component: lazyRouteComponent(() => import('./pages/settings/approvals'), 'ApprovalSettingsPage'),
});
const portalSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/portal',
  component: lazyRouteComponent(() => import('./pages/settings/portal'), 'PortalSettingsPage'),
});
const aiSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/ai',
  component: lazyRouteComponent(() => import('./pages/settings/ai'), 'AiSettingsPage'),
});
const automationsSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/automations',
  component: lazyRouteComponent(() => import('./pages/settings/automations'), 'AutomationsSettingsPage'),
});
const adminSettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/admin',
  component: lazyRouteComponent(() => import('./pages/settings/admin'), 'AdminSettingsPage'),
});
const onboarding = createRoute({
  getParentRoute: () => app,
  path: '/onboarding',
  component: lazyRouteComponent(() => import('./pages/onboarding/index'), 'OnboardingPage'),
});
const projects = createRoute({
  getParentRoute: () => app,
  path: '/projects',
  component: lazyRouteComponent(() => import('./pages/delivery/projects'), 'ProjectsPage'),
});
const project = createRoute({
  getParentRoute: () => app,
  path: '/projects/$projectId',
  component: lazyRouteComponent(() => import('./pages/delivery/projects'), 'ProjectPage'),
});
const tasks = createRoute({
  getParentRoute: () => app,
  path: '/tasks',
  component: lazyRouteComponent(() => import('./pages/delivery/tasks'), 'TasksPage'),
});
const task = createRoute({
  getParentRoute: () => app,
  path: '/tasks/$taskId',
  component: lazyRouteComponent(() => import('./pages/delivery/tasks'), 'TaskPage'),
});
const deliverable = createRoute({
  getParentRoute: () => app,
  path: '/deliverables/$deliverableId',
  component: lazyRouteComponent(() => import('./pages/delivery/deliverables'), 'DeliverablePage'),
});
const campaigns = createRoute({
  getParentRoute: () => app,
  path: '/campaigns',
  component: lazyRouteComponent(() => import('./pages/delivery/campaigns'), 'CampaignsPage'),
});
const deliverySettings = createRoute({
  getParentRoute: () => app,
  path: '/settings/delivery',
  component: lazyRouteComponent(() => import('./pages/settings/delivery'), 'DeliverySettingsPage'),
});
// The client's decision link (no sign-in; S1.4 until the client portal).
const decide = createRoute({
  getParentRoute: () => publicLayout,
  path: '/decide/$token',
  component: lazyRouteComponent(() => import('./pages/decide'), 'DecisionPage'),
});

// Development-only playgrounds (component spikes); the production build drops them.
const devCharts = createRoute({
  getParentRoute: () => root,
  path: '/dev/charts',
  component: lazyRouteComponent(() => import('./pages/dev-charts'), 'DevChartsPage'),
});

const routeTree = root.addChildren([
  publicLayout.addChildren([login, mfa, signup, verify, forgot, reset, decide]),
  signedIn.addChildren([organizations, security, invitation]),
  app.addChildren([
    home,
    clients,
    client,
    pipeline,
    opportunity,
    leads,
    lead,
    sales,
    proposals,
    proposal,
    agreements,
    agreement,
    invoices,
    payments,
    invoice,
    invoiceRun,
    projects,
    project,
    tasks,
    task,
    deliverable,
    campaigns,
    deliverySettings,
    peopleDirectory,
    person,
    approvalsInbox,
    leavePage,
    calendar,
    timePage,
    expensesPage,
    schedulePage,
    insightsPage,
    approvalSettings,
    portalSettings,
    aiSettings,
    automationsSettings,
    adminSettings,
    onboarding,
    salesSettings,
    structureSettings,
    peopleSettings,
    calendarSettings,
    commercialSettings,
    financeSettings,
    members,
  ]),
  ...(import.meta.env.DEV ? [devCharts] : []), // lazy: never in the production bundle
]);

export const router = createRouter({ routeTree, defaultPreload: 'intent' });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}
