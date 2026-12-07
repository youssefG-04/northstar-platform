import { createRootRoute, createRoute, createRouter, lazyRouteComponent, Outlet } from '@tanstack/react-router';

import { PortalLayout, PublicLayout, RequireClient } from './layout';
import { InvitationPage, LoginPage } from './pages/auth';
import { HomePage } from './pages/home';

const safe = (value: unknown): string | undefined =>
  typeof value === 'string' && value.startsWith('/') && !value.startsWith('//') ? value : undefined; // no open redirect

const root = createRootRoute({ component: Outlet });
const publicLayout = createRoute({ getParentRoute: () => root, id: 'public', component: PublicLayout });
const login = createRoute({
  getParentRoute: () => publicLayout,
  path: '/login',
  validateSearch: (s: Record<string, unknown>) => ({ redirect: safe(s.redirect) }),
  component: LoginPage,
});
const invitation = createRoute({
  getParentRoute: () => publicLayout,
  path: '/invitations/accept',
  validateSearch: (s: Record<string, unknown>) => ({ token: typeof s.token === 'string' ? s.token : undefined }),
  component: InvitationPage,
});
const portal = createRoute({
  getParentRoute: () => root,
  id: 'portal',
  component: () => (
    <RequireClient>
      <PortalLayout />
    </RequireClient>
  ),
});
const home = createRoute({ getParentRoute: () => portal, path: '/', component: HomePage });
const approvals = createRoute({
  getParentRoute: () => portal,
  path: '/approvals',
  validateSearch: (s: Record<string, unknown>) => ({
    decided: s.decided === true || s.decided === 'true' ? true : undefined,
  }),
  component: lazyRouteComponent(() => import('./pages/approvals'), 'ApprovalsPage'),
});
const approval = createRoute({
  getParentRoute: () => portal,
  path: '/approvals/$kind/$id',
  component: lazyRouteComponent(() => import('./pages/approval'), 'ApprovalPage'),
});
const invoices = createRoute({
  getParentRoute: () => portal,
  path: '/invoices',
  component: lazyRouteComponent(() => import('./pages/invoices'), 'InvoicesPage'),
});

const tree = root.addChildren([
  publicLayout.addChildren([login, invitation]),
  portal.addChildren([home, approvals, approval, invoices]),
]);

export const router = createRouter({ routeTree: tree, defaultPreload: 'intent' });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}
