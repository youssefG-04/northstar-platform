// Shared by the load tests (S1.13 part 3; TEST_STRATEGY §5). k6 runs in its container and reaches the API on this
// machine as host.docker.internal; the people and their sessions come from tools/perf/signin.py.
import http from 'k6/http';
import { check } from 'k6';

export const BASE = __ENV.BASE || 'http://host.docker.internal:8013';
export const SESSIONS = JSON.parse(open('/local/perf/sessions.json'));
export const PEOPLE = SESSIONS.people;
/** Atlas Agency's people: the sessions also hold the billing studios' finance managers (PT-2). */
export const ATLAS = PEOPLE.filter((p) => !p.organization || p.organization === SESSIONS.organization);

function headers(person, write) {
  const h = {
    Cookie: `sessionid=${person.sessionid}; csrftoken=${person.csrftoken}`,
  };
  if (write) {
    h['Content-Type'] = 'application/json';
    h['X-CSRFToken'] = person.csrftoken;
    h['Idempotency-Key'] = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }
  return h;
}

/** A read; `name` groups URLs with ids, `kind` is read or dashboard (their targets differ); `tags` adds tags (PT-4). */
export function get(person, path, name, kind = 'read', tags = {}) {
  const response = http.get(`${BASE}${path}`, {
    headers: headers(person, false),
    tags: { name, kind, ...tags },
  });
  check(response, { [`${name} 200`]: (r) => r.status === 200 });
  return response;
}

/** The options of a write, for http.request or http.batch; `extra` adds headers (If-Match), `tags` tags. */
export function writing(person, name, extra = {}, ok = [200, 201], tags = {}) {
  return {
    headers: { ...headers(person, true), ...extra },
    tags: { name, kind: 'write', ...tags },
    responseCallback: http.expectedStatuses(...ok),
  };
}

export function send(person, method, path, body, name, ok = [200, 201], extra = {}, tags = {}) {
  const response = http.request(method, `${BASE}${path}`, JSON.stringify(body), writing(person, name, extra, ok, tags));
  check(response, {
    [`${name} ${ok.join('/')}`]: (r) => ok.includes(r.status),
  });
  return response;
}

export function json(response) {
  try {
    return response.json();
  } catch {
    return null;
  }
}

/** Whether the person holds a permission, or one of a list (in any scope), as the app's navigation decides. */
export function may(person, permission) {
  if (!permission) return true;
  return (Array.isArray(permission) ? permission : [permission]).some((p) => person.may.includes(p));
}

export function pick(list) {
  return list.length ? list[Math.floor(Math.random() * list.length)] : undefined;
}

/** The run's summary, kept with the results (.local/perf), and the usual text on the terminal. */
export function summary(name) {
  return (data) => {
    const stamp = new Date().toISOString().replace(/[:.]/g, '-');
    const rows = Object.entries(data.metrics)
      .filter(([key]) => key.startsWith('http_req_duration{'))
      .map(
        ([key, m]) =>
          `${key.padEnd(70)} p95 ${m.values['p(95)'].toFixed(0).padStart(6)} ms  med ${m.values.med.toFixed(0).padStart(5)} ms`,
      )
      .sort();
    const failed = data.metrics.http_req_failed?.values.rate ?? 0;
    const text = [
      `${name}: ${data.metrics.http_reqs?.values.count ?? 0} requests, ${(failed * 100).toFixed(3)}% failed`,
      ...rows,
      ...Object.entries(data.metrics)
        .filter(([, m]) => m.thresholds)
        .flatMap(([key, m]) => Object.entries(m.thresholds).map(([t, r]) => `${r.ok ? 'PASS' : 'FAIL'} ${key} ${t}`)),
    ].join('\n');
    return {
      stdout: `${text}\n`,
      [`/local/perf/${name}-${stamp}.json`]: JSON.stringify(data, null, 1),
    };
  };
}
