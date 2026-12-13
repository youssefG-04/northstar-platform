// PT-5 (TEST_STRATEGY §5): large-tenant analytics. Atlas Agency's leaders, managers and finance open every home view
// and the reports over long ranges (a quarter, a year; profitability also three years), with little pause.
// Target: dashboards p95 < 1.5 s from the read models. The nightly reconciliation is timed apart:
// `make perf-job JOB=reconcile` (target < 15 min).
//   VUS (30), HOLD (5m).
import { sleep } from 'k6';

import { PEOPLE, get, may, pick, summary } from './lib.js';

const VUS = Number(__ENV.VUS || 30);
const HOLD = __ENV.HOLD || '5m';
const VIEWS = ['owner', 'finance', 'operations', 'people', 'sales', 'account', 'project', 'member'];
const READERS = PEOPLE.filter((p) => !['team_member', 'team_lead'].includes(p.role));

const thresholds = {
  'http_req_duration{kind:dashboard}': ['p(95)<1500'],
  http_req_failed: ['rate<0.001'],
};
for (const name of ['home', 'profitability', 'utilization', 'burn'])
  thresholds[`http_req_duration{name:${name}}`] = ['p(95)<60000']; // listed, not judged

export const options = {
  scenarios: {
    analytics: {
      executor: 'ramping-vus',
      stages: [
        { duration: '30s', target: VUS },
        { duration: HOLD, target: VUS },
        { duration: '15s', target: 0 },
      ],
    },
  },
  thresholds,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

function month(offset) {
  const d = new Date();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + offset);
  return d.toISOString().slice(0, 7);
}

function day(daysAgo) {
  return new Date(Date.now() - daysAgo * 86_400_000).toISOString().slice(0, 10);
}

const SPANS = [-2, -11]; // a quarter and a year (months before this one): the most the homes and utilization allow
const LONG = [-2, -11, -35]; // profitability also over three years

export default function () {
  const person = READERS[((__VU - 1) * 7) % READERS.length];
  const span = pick(SPANS);
  const pages = [
    [
      0.4,
      null,
      () =>
        get(
          person,
          `/api/v1/home?view=${pick(VIEWS)}&from=${month(span)}&to=${month(0)}&compare=previous`,
          'home',
          'dashboard',
        ),
    ], // a home the person may not open answers with their default
    [
      0.25,
      'finance.cost:read',
      () =>
        get(
          person,
          `/api/v1/analytics/profitability?from=${month(pick(LONG))}&to=${month(0)}` +
            `&by=${pick(['client', 'agreement', 'project'])}`,
          'profitability',
          'dashboard',
        ),
    ],
    [
      0.25,
      'resourcing.schedule:read',
      () =>
        get(
          person,
          `/api/v1/analytics/utilization?from=${day(-span * 30)}` + `&to=${day(0)}&by=${pick(['person', 'unit'])}`,
          'utilization',
          'dashboard',
        ),
    ],
    [
      0.1,
      ['delivery.projects:read', 'commercial.contracts:read'], // either (analytics/burn)
      () => get(person, `/api/v1/analytics/burn?kind=${pick(['project', 'retainer'])}`, 'burn', 'dashboard'),
    ],
  ].filter(([, permission]) => may(person, permission));
  let n = Math.random() * pages.reduce((sum, [w]) => sum + w, 0);
  const [, , page] = pages.find(([w]) => (n -= w) < 0) ?? pages[0];
  page();
  sleep(0.5 + Math.random());
}

export const handleSummary = summary('pt5');
