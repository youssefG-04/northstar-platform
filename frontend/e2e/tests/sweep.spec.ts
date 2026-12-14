/**
 * S1.13 part 5b: the accessibility and localization sweep (ACCEPTANCE_CRITERIA §3). Every route of the staff app and
 * the client portal, opened as someone who may open it: WCAG 2.2 AA with axe, the language's direction, and no
 * sideways scrolling. On the desktop in English and light and in Arabic and dark; on the phone in Arabic and light.
 * A route missing from the sweep fails the first test. Nothing here changes data.
 */
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

import { expect, test, type Page } from '@playwright/test';

import { expectAccessible, expectDirection, expectNoHorizontalOverflow, prefer } from '../support/fixtures';
import {
  CLIENT_STATE,
  DESIGNER_STATE,
  OWNER_STATE,
  PAPYRUS_STATE,
  PORTAL,
  seed,
  SEED_DAY_HEADERS,
} from '../support/seed';

const APPS = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'apps');
const LOADING = { en: 'Loading', ar: 'جارٍ التحميل' } as const;

type Who = string | 'nobody';
interface Route {
  path: string; // as in the router
  who: Who; // whose session opens it
  portal?: true;
  /** For a route with an id: the API list it comes from, and the field that holds it. */
  id?: { api: string; field?: string; pick?: (row: Record<string, unknown>) => boolean };
  /** The URL to open, when not the path with its id. */
  url?: () => string;
}

const ROUTES: Route[] = [
  // signing in, without a session
  { path: '/account/login', who: 'nobody' },
  { path: '/account/signup', who: 'nobody' },
  { path: '/account/password/forgot', who: 'nobody' },
  { path: '/account/password/reset/$key', who: 'nobody', url: () => '/account/password/reset/not-a-key' },
  { path: '/account/verify-email/$key', who: 'nobody', url: () => '/account/verify-email/not-a-key' },
  { path: '/invitations/accept', who: 'nobody' },
  { path: '/decide/$token', who: 'nobody', url: () => `/decide/${seed().commercial.view_token}` },
  // the staff app, as Nile Creative's owner (whose data no test changes)
  { path: '/organizations', who: OWNER_STATE },
  { path: '/account/security', who: OWNER_STATE },
  { path: '/', who: OWNER_STATE },
  { path: '/settings/members', who: OWNER_STATE },
  { path: '/clients', who: OWNER_STATE },
  { path: '/clients/$companyId', who: OWNER_STATE, id: { api: '/api/v1/companies' } },
  { path: '/pipeline', who: OWNER_STATE },
  { path: '/opportunities/$opportunityId', who: OWNER_STATE, id: { api: '/api/v1/opportunities' } },
  { path: '/leads', who: OWNER_STATE },
  { path: '/leads/$leadId', who: OWNER_STATE, id: { api: '/api/v1/leads' } },
  { path: '/sales', who: OWNER_STATE },
  { path: '/proposals', who: OWNER_STATE },
  { path: '/proposals/$proposalId', who: OWNER_STATE, id: { api: '/api/v1/proposals' } },
  { path: '/agreements', who: OWNER_STATE },
  { path: '/agreements/$agreementId', who: OWNER_STATE, id: { api: '/api/v1/agreements' } },
  { path: '/invoices', who: OWNER_STATE },
  { path: '/invoices/$invoiceId', who: OWNER_STATE, id: { api: '/api/v1/invoices' } },
  { path: '/payments', who: OWNER_STATE },
  { path: '/invoice-runs/$runId', who: OWNER_STATE, id: { api: '/api/v1/invoice-runs' } },
  { path: '/people', who: OWNER_STATE },
  { path: '/people/$membershipId', who: OWNER_STATE, id: { api: '/api/v1/people', field: 'membership_id' } },
  { path: '/approvals', who: OWNER_STATE },
  { path: '/leave', who: OWNER_STATE },
  { path: '/time', who: DESIGNER_STATE }, // the owner logs no time of their own
  { path: '/expenses', who: OWNER_STATE },
  { path: '/insights', who: OWNER_STATE },
  { path: '/schedule', who: OWNER_STATE },
  { path: '/calendar', who: OWNER_STATE },
  { path: '/projects', who: OWNER_STATE },
  { path: '/projects/$projectId', who: OWNER_STATE, id: { api: '/api/v1/projects' } },
  { path: '/tasks', who: OWNER_STATE },
  { path: '/tasks/$taskId', who: OWNER_STATE, id: { api: '/api/v1/tasks' } },
  { path: '/deliverables/$deliverableId', who: OWNER_STATE, id: { api: '/api/v1/deliverables' } },
  { path: '/campaigns', who: OWNER_STATE },
  { path: '/settings/sales', who: OWNER_STATE },
  { path: '/settings/commercial', who: OWNER_STATE },
  { path: '/settings/finance', who: OWNER_STATE },
  { path: '/settings/structure', who: OWNER_STATE },
  { path: '/settings/people', who: OWNER_STATE },
  { path: '/settings/calendar', who: OWNER_STATE },
  { path: '/settings/approvals', who: OWNER_STATE },
  { path: '/settings/portal', who: OWNER_STATE },
  { path: '/settings/ai', who: OWNER_STATE },
  { path: '/settings/automations', who: OWNER_STATE },
  { path: '/settings/admin', who: OWNER_STATE },
  { path: '/settings/delivery', who: OWNER_STATE },
  { path: '/onboarding', who: PAPYRUS_STATE }, // a new organization, only looked at
  // the client portal, as Sun Hotels' client user
  { path: '/login', who: 'nobody', portal: true },
  { path: '/invitations/accept', who: 'nobody', portal: true },
  { path: '/', who: CLIENT_STATE, portal: true },
  { path: '/approvals', who: CLIENT_STATE, portal: true },
  {
    path: '/approvals/$kind/$id',
    who: CLIENT_STATE,
    portal: true,
    id: { api: '/api/v1/portal/approvals' },
  },
  { path: '/invoices', who: CLIENT_STATE, portal: true },
];

/** Routes not swept, and why. */
const NOT_SWEPT: Record<string, string> = {
  '/account/mfa': 'only reached half signed in: auth.spec.ts signs in through it',
  '/dev/charts': 'a development page, not in production builds',
};

function routerPaths(app: 'staff' | 'portal'): string[] {
  const source = readFileSync(join(APPS, app, 'src', 'router.tsx'), 'utf8');
  return [...source.matchAll(/path: '([^']*)'/g)].map((m) => m[1] ?? '');
}

test('every route of both apps is swept', () => {
  const swept = (portal: boolean) => ROUTES.filter((r) => !!r.portal === portal).map((r) => r.path);
  const staff = routerPaths('staff').filter((p) => !(p in NOT_SWEPT));
  expect([...staff].sort()).toEqual([...swept(false)].sort());
  expect([...routerPaths('portal')].sort()).toEqual([...swept(true)].sort());
});

async function url(page: Page, route: Route): Promise<string> {
  const base = route.portal ? PORTAL : '';
  if (route.url) return base + route.url();
  if (!route.id) return base + route.path;
  const response = await page.request.get(base + route.id.api, { headers: SEED_DAY_HEADERS });
  expect(response.ok(), `${route.id.api} answered ${response.status()}`).toBe(true);
  const body = (await response.json()) as Record<string, unknown>[] | { items: Record<string, unknown>[] };
  const rows = Array.isArray(body) ? body : body.items;
  const row = rows.find(route.id.pick ?? (() => true));
  if (!row) throw new Error(`no row in ${route.id.api} to open ${route.path}`);
  const field = route.id.field ?? 'id';
  let path = route.path.replace(/\$[a-zA-Z]*Id|\$id/, String(row[field]));
  if (path.includes('$kind')) path = path.replace('$kind', String(row.kind));
  return base + path;
}

const RUNS = [
  { project: 'desktop', locale: 'en', theme: 'light' },
  { project: 'desktop', locale: 'ar', theme: 'dark' },
  { project: 'mobile', locale: 'ar', theme: 'light' },
] as const;

for (const route of ROUTES) {
  const app = route.portal ? 'portal' : 'staff';
  test.describe(`${app} ${route.path}`, () => {
    if (route.who !== 'nobody') test.use({ storageState: route.who });
    else test.use({ storageState: { cookies: [], origins: [] } });

    for (const run of RUNS) {
      test(`${run.locale} ${run.theme}`, async ({ page }, info) => {
        test.skip(info.project.name !== run.project, `${run.locale} ${run.theme} runs on the ${run.project}`);
        await prefer(page, run.locale, run.theme);
        await page.goto(await url(page, route));
        await expect(page.getByRole('heading', { level: 1 }).first()).toBeVisible();
        await expect(page.getByRole('status', { name: LOADING[run.locale] })).toHaveCount(0);
        await expectDirection(page, run.locale);
        await expectAccessible(page);
        await expectNoHorizontalOverflow(page);
      });
    }
  });
}
