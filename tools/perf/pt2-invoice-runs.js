// PT-2 (TEST_STRATEGY §5): the month-end invoice run. Twenty agencies at once, each with 200 agreements due this month,
// e-invoicing on: each agency's finance manager starts the month's run, then issues every draft, four at a time.
// Targets: each run < 60 s; no gap in the invoice numbers (N-5), checked after the run by `make perf-job JOB=numbering`,
// which also checks that every issued invoice has its e-invoice submission.
import http from 'k6/http';
import { check } from 'k6';
import { Counter, Trend } from 'k6/metrics';

import { BASE, PEOPLE, send, summary, writing } from './lib.js';

const STUDIOS = JSON.parse(open('/local/perf-seed.json')).billing;
const runSeconds = new Trend('run_seconds');
const issueAllSeconds = new Trend('issue_all_seconds');
const drafts = new Counter('drafts');
const issued = new Counter('issued');

export const options = {
  scenarios: {
    month_end: { executor: 'per-vu-iterations', vus: STUDIOS.length, iterations: 1, maxDuration: '30m' },
  },
  thresholds: {
    run_seconds: ['max<60'],
    http_req_failed: ['rate<0.001'],
    'http_req_duration{name:start run}': ['max<60000'], // listed, judged by run_seconds
    'http_req_duration{name:issue invoice}': ['p(95)<60000'], // listed, not judged
    issue_all_seconds: ['max<3600'], // listed, not judged
  },
  summaryTrendStats: ['avg', 'med', 'p(95)', 'max'],
};

function cairo() {
  return new Date(Date.now() + 2 * 3600 * 1000); // the agencies' own day (UTC+2)
}

export default function () {
  const studio = STUDIOS[__VU - 1];
  const person = PEOPLE.find((p) => p.email === studio.email);
  const now = cairo();
  const today = now.toISOString().slice(0, 10);
  const through = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 0)).toISOString().slice(0, 10);

  const began = Date.now();
  const run = send(
    person,
    'POST',
    '/api/v1/invoice-runs',
    { legal_entity_id: studio.legal_entity, through },
    'start run',
  );
  runSeconds.add((Date.now() - began) / 1000);
  const proposals = (run.json('proposals') || []).filter((p) => p.status === 'draft');
  drafts.add(proposals.length);
  check(proposals, { 'a draft for every agreement': (p) => p.length === studio.agreements });

  const issuing = Date.now();
  for (let i = 0; i < proposals.length; i += 4) {
    const answers = http.batch(
      proposals.slice(i, i + 4).map((p) => ({
        method: 'POST',
        url: `${BASE}/api/v1/invoices/${p.id}/issue`,
        body: JSON.stringify({ today }),
        params: writing(person, 'issue invoice', { 'If-Match': `"${p.version}"` }),
      })),
    );
    for (const answer of answers) {
      if (check(answer, { 'issue invoice 200': (r) => r.status === 200 })) issued.add(1);
    }
  }
  issueAllSeconds.add((Date.now() - issuing) / 1000);
}

export const handleSummary = summary('pt2');
