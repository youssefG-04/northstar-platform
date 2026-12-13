// PT-1 (TEST_STRATEGY §5): the interactive mix for the largest tenant. Each virtual user is one of Atlas Agency's people
// and works as their role does: staff log time and follow their tasks, project managers their projects, account
// managers their clients, finance its invoices, leaders the dashboards. A page every 3 to 8 seconds.
// Targets: reads p95 < 300 ms, writes p95 < 600 ms, dashboards p95 < 1.5 s, errors < 0.1%.
//   VUS (200), HOLD (30m): the load and how long it is held, after a two-minute ramp.
import { sleep } from 'k6';

import { PEOPLE, get, may, pick, send, summary } from './lib.js';

const VUS = Number(__ENV.VUS || 200);
const HOLD = __ENV.HOLD || '30m';
const IDS = JSON.parse(open('/local/perf-seed.json')).ids;
const DAYS = 7 * 24 * 3600 * 1000;

// one entry per kind of page, so the summary shows each one's p95
const NAMES = [
  'home',
  'notifications',
  'time week',
  'tasks mine',
  'board mine',
  'task',
  'task time',
  'projects',
  'project',
  'tasks of project',
  'board of project',
  'burn',
  'timesheets',
  'companies',
  'company',
  'activities of company',
  'invoices',
  'invoice',
  'profitability',
  'utilization',
  'memberships',
  'log time',
  'create task',
  'create activity',
];
const thresholds = {
  'http_req_duration{kind:read}': ['p(95)<300'],
  'http_req_duration{kind:write}': ['p(95)<600'],
  'http_req_duration{kind:dashboard}': ['p(95)<1500'],
  http_req_failed: ['rate<0.001'],
};
for (const name of NAMES) thresholds[`http_req_duration{name:${name}}`] = ['p(95)<60000']; // listed, not judged

export const options = {
  scenarios: {
    interactive: {
      executor: 'ramping-vus',
      stages: [
        { duration: '2m', target: VUS },
        { duration: HOLD, target: VUS },
        { duration: '30s', target: 0 },
      ],
      gracefulRampDown: '30s',
    },
  },
  thresholds,
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

const WORKERS = new Set(['team_member', 'team_lead', 'department_head']);
const SALES = new Set(['account_manager', 'sales_manager', 'sales_rep']);
const FINANCE = new Set(['finance_manager', 'finance_staff']);

function cairoToday() {
  return new Date(Date.now() + 2 * 3600 * 1000).toISOString().slice(0, 10); // the agency's own day (UTC+2)
}

function month(offset) {
  const d = new Date();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + offset);
  return d.toISOString().slice(0, 7); // whole months: YYYY-MM
}

function day(offset) {
  return new Date(Date.now() + offset).toISOString().slice(0, 10); // utilization takes days
}

// the clients a salesperson can open: theirs, as their list shows them (once per virtual user)
let clients = null;
function myClients(p) {
  if (clients === null) {
    const page = get(p, '/api/v1/companies?limit=50', 'companies').json();
    clients = (page && page.items ? page.items : []).map((c) => c.id);
  }
  return clients;
}

const pages = {
  worker: [
    [3, (p) => get(p, '/api/v1/time/week', 'time week')],
    [2, (p) => get(p, '/api/v1/tasks?filter[mine]=true', 'tasks mine')],
    [1, (p) => get(p, '/api/v1/tasks/board?filter[mine]=true', 'board mine')],
    [
      2,
      (p) => {
        const task = pick(p.tasks);
        if (!task) return;
        get(p, `/api/v1/tasks/${task}`, 'task');
        get(p, `/api/v1/time/tasks/${task}`, 'task time');
      },
    ],
    [
      3,
      (p) => {
        const task = pick(p.tasks);
        if (task)
          send(
            p,
            'PUT',
            '/api/v1/time/entries',
            {
              task_id: task,
              date: cairoToday(),
              minutes: 15 * (1 + Math.floor(Math.random() * 8)),
            },
            'log time',
          ); // sets that task's day: never past 24 h
      },
    ],
    [1, (p) => get(p, '/api/v1/home', 'home', 'dashboard')],
    [1, (p) => get(p, '/api/v1/notifications?limit=20', 'notifications')],
  ],
  manager: [
    [2, (p) => get(p, '/api/v1/projects?filter[status]=active', 'projects')],
    [
      3,
      (p) => {
        const project = pick(p.projects); // a manager opens the projects they run
        if (!project) return;
        get(p, `/api/v1/projects/${project}`, 'project');
        get(p, `/api/v1/tasks?filter[project_id]=${project}`, 'tasks of project');
      },
    ],
    [
      1,
      (p) => {
        const project = pick(p.projects);
        if (project) get(p, `/api/v1/tasks/board?filter[project_id]=${project}`, 'board of project');
      },
    ],
    [
      1,
      (p) => get(p, '/api/v1/analytics/burn', 'burn', 'dashboard'),
      ['delivery.projects:read', 'commercial.contracts:read'],
    ],
    [1, (p) => get(p, '/api/v1/timesheets?filter[status]=submitted', 'timesheets')],
    [1, (p) => get(p, '/api/v1/home', 'home', 'dashboard')],
    [
      1,
      (p) => {
        const project = pick(p.projects);
        if (project)
          send(
            p,
            'POST',
            '/api/v1/tasks',
            { project_id: project, title: `Load test task ${Date.now()}` },
            'create task',
          );
      },
    ],
  ],
  sales: [
    [
      3,
      (p) => {
        clients = null; // the list again
        myClients(p);
      },
    ],
    [
      3,
      (p) => {
        const company = pick(myClients(p));
        if (!company) return;
        get(p, `/api/v1/companies/${company}`, 'company');
        get(p, `/api/v1/activities?filter[company_id]=${company}`, 'activities of company');
      },
    ],
    [
      1,
      (p) => {
        const company = pick(myClients(p));
        if (company)
          send(
            p,
            'POST',
            '/api/v1/activities',
            { kind: 'call', subject: 'Follow-up call', company_id: company },
            'create activity',
          );
      },
    ],
    [1, (p) => get(p, '/api/v1/home', 'home', 'dashboard')],
  ],
  finance: [
    [2, (p) => get(p, '/api/v1/invoices', 'invoices')],
    [3, (p) => get(p, `/api/v1/invoices/${pick(IDS.invoices)}`, 'invoice')],
    [
      1,
      (p) =>
        get(
          p,
          `/api/v1/analytics/profitability?from=${month(-3)}&to=${month(0)}&by=client`,
          'profitability',
          'dashboard',
        ),
      'finance.cost:read',
    ],
    [1, (p) => get(p, '/api/v1/home', 'home', 'dashboard')],
  ],
  leader: [
    [3, (p) => get(p, '/api/v1/home', 'home', 'dashboard')],
    [
      1,
      (p) =>
        get(
          p,
          `/api/v1/analytics/utilization?from=${day(-8 * DAYS)}&to=${day(0)}&by=person`,
          'utilization',
          'dashboard',
        ),
      'resourcing.schedule:read',
    ],
    [
      1,
      (p) =>
        get(
          p,
          `/api/v1/analytics/profitability?from=${month(-3)}&to=${month(0)}&by=project`,
          'profitability',
          'dashboard',
        ),
      'finance.cost:read',
    ],
    [1, (p) => get(p, '/api/v1/projects?filter[status]=active', 'projects'), 'delivery.projects:read'],
    [1, (p) => get(p, '/api/v1/memberships?limit=50', 'memberships'), 'iam.users:read'],
  ],
};

function persona(person) {
  if (WORKERS.has(person.role)) return 'worker';
  if (person.role === 'project_manager') return 'manager';
  if (SALES.has(person.role)) return 'sales';
  if (FINANCE.has(person.role)) return 'finance';
  return 'leader';
}

// [weight, page, the permission its link needs]: a person opens only the pages their navigation shows
function weighted(person, list) {
  const open = list.filter(([, , permission]) => may(person, permission));
  let n = Math.random() * open.reduce((sum, [w]) => sum + w, 0);
  for (const [w, page] of open) if ((n -= w) < 0) return page;
  return open[0][1];
}

export default function () {
  const person = PEOPLE[((__VU - 1) * 7) % PEOPLE.length]; // 7 and 150 share no factor: any VUS mixes the roles
  weighted(person, pages[persona(person)])(person);
  sleep(3 + Math.random() * 5);
}

export const handleSummary = summary('pt1');
