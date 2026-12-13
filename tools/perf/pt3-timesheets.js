// PT-3 (TEST_STRATEGY §5): the Monday timesheet peak. 300 agencies of 20 people; 90% of the staff open last week and
// submit it. The plan's peak is 90% within two hours; here the same submissions arrive four times as fast, in about
// half an hour (RATE, 3 a second). Targets: p95 < 600 ms; no lock contention errors (no 409 or 5xx).
// Sessions come from `make perf-sessions` (perf_sessions), not from signin.py.
import exec from 'k6/execution';
import { Counter } from 'k6/metrics';

import { get, send, summary } from './lib.js';

const TEAM = JSON.parse(open('/local/perf/team-sessions.json')).people;
const SUBMITTING = Math.floor(TEAM.length * 0.9);
const RATE = Number(__ENV.RATE || 3);
const contention = new Counter('contention');

export const options = {
  scenarios: {
    monday: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: `${Math.ceil(SUBMITTING / RATE)}s`,
      preAllocatedVUs: 30,
      maxVUs: 300,
    },
  },
  thresholds: {
    'http_req_duration{kind:read}': ['p(95)<600'],
    'http_req_duration{kind:write}': ['p(95)<600'],
    http_req_failed: ['rate<0.001'],
    contention: ['count<1'],
    'http_req_duration{name:time week}': ['p(95)<60000'], // listed, not judged
    'http_req_duration{name:submit week}': ['p(95)<60000'], // listed, not judged
  },
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
};

export default function () {
  const person = TEAM[exec.scenario.iterationInTest];
  if (!person || exec.scenario.iterationInTest >= SUBMITTING) return;
  const week = get(person, `/api/v1/time/week?date=${person.week_start}`, 'time week').json();
  const answer = send(
    person,
    'POST',
    '/api/v1/time/week/submit',
    { week_start: person.week_start },
    'submit week',
    [200],
    { 'If-Match': `"${week.version}"` },
  );
  if (answer.status === 409 || answer.status >= 500) contention.add(1);
}

export const handleSummary = summary('pt3');
