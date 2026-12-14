// PT-4 (TEST_STRATEGY §5; ST-DOS-02): fairness across 1,000 organizations. One person of each of the 999 small
// organizations works throughout, RATE pages a second in all. The run has three phases of PHASE each:
//   quiet  only the others;
//   flood  Atlas floods the assistant (ASKERS of its people ask again as soon as they are answered; the rehearsal
//          model takes NS_AI_REHEARSAL_SECONDS a reply) and its Owner asks for the export every few seconds
//          (one is built; the others are refused, one an hour);
//   limit  the rate-limit review (S1.13 decision 4): Atlas's people open their home at LIMIT_RATE a second, above
//          their organization's 6,000 a minute. Recorded, not judged.
// Targets: the others' p95 during the flood within 10% of theirs before it (`tools/perf/check.py`, run by `make perf`);
// the caps engage (questions refused while the organization's slots are taken, the monthly cap reached, one export
// at a time and one an hour); the others' reads within their PT-1 target, and none of their requests failing.
// Sessions: Atlas's from signin.py, the others' from `make perf-sessions`.
import { sleep } from 'k6';
import { SharedArray } from 'k6/data';
import exec from 'k6/execution';
import http from 'k6/http';
import { Counter } from 'k6/metrics';

import { ATLAS, BASE, get, json, may, send, summary } from './lib.js';

const OTHERS = new SharedArray('others', () => JSON.parse(open('/local/perf/team-sessions.json')).quiet);
// parsed once for all virtual users: the dataset's description is megabytes
const SEED = new SharedArray('seed', () => {
  const seed = JSON.parse(open('/local/perf-seed.json'));
  return [{ organization: seed.organization, password: seed.password }];
})[0];
const OWNER = ATLAS.find((p) => p.role === 'owner');
const ASKERS = ATLAS.filter((p) => may(p, 'ai.assistant:use')).slice(0, Number(__ENV.ASKERS || 30));
const LIMITERS = ATLAS.filter((p) => p.role !== 'owner').slice(0, 10); // 10 people: each well under 1,200 a minute
const PHASE = Number(__ENV.PHASE_MINUTES || 6) * 60;
const SETTLE = 30; // seconds after each phase begins that count for neither phase
const RATE = Number(__ENV.RATE || 20);
const LIMIT_RATE = Number(__ENV.LIMIT_RATE || 110); // 6,600 a minute

const busy = new Counter('ai_busy');
const overCap = new Counter('ai_over_cap');
const answered = new Counter('ai_answered');
const exportsAsked = new Counter('exports_asked');
const exportsTooSoon = new Counter('exports_too_soon'); // refused: one an hour
const exportsReady = new Counter('exports_ready'); // built during the flood
const exportsOpen = new Counter('exports_open_at_once'); // more than one open export at a time
const limited = new Counter('rate_limited');

export const options = {
  scenarios: {
    others: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: `${3 * PHASE}s`,
      preAllocatedVUs: 20,
      maxVUs: 100,
      exec: 'others',
    },
    ai_flood: {
      executor: 'constant-vus',
      vus: ASKERS.length,
      duration: `${PHASE}s`,
      startTime: `${PHASE}s`,
      exec: 'ask',
    },
    export_flood: {
      executor: 'constant-vus',
      vus: 1,
      duration: `${PHASE}s`,
      startTime: `${PHASE}s`,
      exec: 'exportAgain',
    },
    limit: {
      executor: 'constant-arrival-rate',
      rate: LIMIT_RATE,
      timeUnit: '1s',
      duration: `${PHASE}s`,
      startTime: `${2 * PHASE}s`,
      preAllocatedVUs: 30,
      maxVUs: 100,
      exec: 'atLimit',
    },
  },
  thresholds: {
    'http_req_duration{who:others,phase:quiet}': ['p(95)<300'],
    'http_req_duration{who:others,phase:flood}': ['p(95)<300'],
    'http_req_duration{who:others,phase:limit}': ['p(95)<60000'], // listed, not judged
    'http_req_failed{who:others}': ['rate<0.001'],
    'http_req_duration{who:atlas,name:ask}': ['p(95)<60000'], // listed, not judged
    'http_req_duration{who:atlas,name:home at limit}': ['p(95)<60000'], // listed, not judged
    ai_busy: ['count>0'],
    ai_over_cap: ['count>0'],
    exports_asked: ['count>0'],
    exports_too_soon: ['count>0'],
    exports_ready: ['count>0'],
    exports_open_at_once: ['count<1'],
    rate_limited: ['count>0'],
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

// the others' phase, from the start of their scenario (which starts with the run)
function phase() {
  const t = (Date.now() - exec.scenario.startTime) / 1000;
  const n = Math.floor(t / PHASE);
  if (t - n * PHASE < SETTLE) return 'settling';
  return ['quiet', 'flood', 'limit'][n] || 'after';
}

const PAGES = [
  [3, (p, tags) => get(p, '/api/v1/time/week', 'time week', 'read', tags)],
  [2, (p, tags) => get(p, '/api/v1/tasks?filter[mine]=true', 'tasks mine', 'read', tags)],
  [1, (p, tags) => get(p, '/api/v1/notifications?limit=20', 'notifications', 'read', tags)],
  [1, (p, tags) => get(p, '/api/v1/home', 'home', 'dashboard', tags)],
];
const WEIGHTS = PAGES.reduce((sum, [w]) => sum + w, 0);

export function others() {
  const person = OTHERS[Math.floor(Math.random() * OTHERS.length)];
  let roll = Math.random() * WEIGHTS;
  for (const [weight, page] of PAGES) {
    roll -= weight;
    if (roll < 0) return page(person, { who: 'others', phase: phase() });
  }
}

function problem(response) {
  const body = json(response);
  return body && body.code;
}

export function ask() {
  const person = ASKERS[(exec.vu.idInTest - 1) % ASKERS.length];
  const answer = send(
    person,
    'POST',
    '/api/v1/ai/conversations',
    { question: 'What needs my attention today?', language: 'en' },
    'ask',
    [201, 429],
    {},
    { who: 'atlas' },
  );
  if (answer.status === 201) answered.add(1);
  else if (problem(answer) === 'ai.busy') busy.add(1);
  else if (problem(answer) === 'ai.over_cap') overCap.add(1);
  if (answer.status === 429) sleep(1); // as the panel would: the message, then the person asks again
}

let confirmedAt = 0;
const built = new Set();
export function exportAgain() {
  if (Date.now() - confirmedAt > 4 * 60 * 1000) {
    send(OWNER, 'POST', '/_allauth/browser/v1/auth/reauthenticate', { password: SEED.password }, 'confirm password',
      [200], {}, { who: 'atlas' }); // prettier-ignore
    confirmedAt = Date.now();
  }
  const asked = send(OWNER, 'POST', '/api/v1/organization/export', {}, 'export', [202, 429], {}, { who: 'atlas' });
  if (asked.status === 202) exportsAsked.add(1);
  else if (problem(asked) === 'export.too_soon') exportsTooSoon.add(1);
  const listed = json(get(OWNER, '/api/v1/organization/exports', 'exports', 'read', { who: 'atlas' }));
  const recent = Array.isArray(listed) ? listed : []; // refused while Atlas is at its limit
  if (recent.filter((e) => e.status === 'queued' || e.status === 'running').length > 1) exportsOpen.add(1);
  for (const e of recent) {
    if (e.status === 'ready' && Date.parse(e.finished_at) > exec.scenario.startTime && !built.has(e.id)) {
      built.add(e.id);
      exportsReady.add(1);
    }
  }
  sleep(3);
}

export function atLimit() {
  const person = LIMITERS[exec.scenario.iterationInTest % LIMITERS.length];
  const response = http.get(`${BASE}/api/v1/home`, {
    headers: { Cookie: `sessionid=${person.sessionid}; csrftoken=${person.csrftoken}` },
    tags: { name: 'home at limit', kind: 'dashboard', who: 'atlas' },
    responseCallback: http.expectedStatuses(200, 429),
  });
  if (response.status === 429) limited.add(1);
}

export const handleSummary = summary('pt4');
