/**
 * OWASP ZAP's baseline, passive only, against the running apps (dast.config.ts). ZAP runs in its container and reaches
 * this machine as host.docker.internal; every request carries a signed-in session: the Owner's for the staff app and
 * the API, the client user's for the portal. The API is scanned from its contract (openapi.json), in safe mode: the
 * contract's requests are sent and their answers inspected, nothing is attacked.
 */
import { execFileSync } from 'node:child_process';
import { copyFileSync, mkdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { expect, test } from '@playwright/test';

import { CLIENT_STATE, OWNER_STATE } from '../support/seed';
import { API_PORT, PORTAL_PORT, WEB_PORT } from '../support/slot';

const ZAP = process.env.ZAP_IMAGE ?? 'zaproxy/zap-stable:2.17.1';
const HOST = 'host.docker.internal';
const REPORTS = resolve(import.meta.dirname, '../../../.local/dast');

interface Alert {
  alert: string;
  riskcode: string;
  riskdesc: string;
  count: string;
}

function cookies(state: string): string {
  const saved = JSON.parse(readFileSync(state, 'utf8')) as { cookies: { name: string; value: string }[] };
  return saved.cookies.map((c) => `${c.name}=${c.value}`).join('; ');
}

/**
 * ZAP adds this header to every request it sends to the host (ZAP_AUTH_HEADER*). The value goes through the
 * environment, so the session never appears on a command line.
 */
function signedIn(state: string): NodeJS.ProcessEnv {
  return { ZAP_AUTH_HEADER: 'Cookie', ZAP_AUTH_HEADER_VALUE: cookies(state), ZAP_AUTH_HEADER_SITE: HOST };
}

function zap(name: string, session: NodeJS.ProcessEnv, args: string[]): Alert[] {
  // -I: warnings never fail ZAP itself; the verdict below reads the report
  const command = [
    'run',
    '--rm',
    '-v',
    `${REPORTS}:/zap/wrk:rw`,
    ...Object.keys(session).flatMap((key) => ['-e', key]),
    ZAP,
    ...args,
    '-J',
    `${name}.json`,
    '-r',
    `${name}.html`,
    '-I',
  ];
  execFileSync('docker', command, { stdio: 'inherit', timeout: 30 * 60_000, env: { ...process.env, ...session } });
  const report = JSON.parse(readFileSync(resolve(REPORTS, `${name}.json`), 'utf8')) as {
    site: { alerts: Alert[] }[];
  };
  return report.site.flatMap((s) => s.alerts);
}

test('ZAP baseline: no high-risk alert in the staff app, the portal or the API', () => {
  mkdirSync(REPORTS, { recursive: true });
  copyFileSync(
    resolve(import.meta.dirname, '../../packages/api-client/openapi.json'),
    resolve(REPORTS, 'openapi.json'),
  );
  const found = {
    staff: zap('staff', signedIn(OWNER_STATE), ['zap-baseline.py', '-t', `http://${HOST}:${WEB_PORT}/`, '-m', '3']),
    portal: zap('portal', signedIn(CLIENT_STATE), [
      'zap-baseline.py',
      '-t',
      `http://${HOST}:${PORTAL_PORT}/`,
      '-m',
      '3',
    ]),
    api: zap('api', signedIn(OWNER_STATE), [
      'zap-api-scan.py',
      '-t',
      '/zap/wrk/openapi.json',
      '-f',
      'openapi',
      '-O',
      `http://${HOST}:${API_PORT}`,
      '-S',
    ]),
  };
  for (const [name, alerts] of Object.entries(found))
    console.log(
      `${name}: ${alerts.map((a) => `${a.riskdesc.split(' ')[0]} ${a.alert} (${a.count})`).join('; ') || 'no alerts'}`,
    );
  const high = Object.entries(found).flatMap(([name, alerts]) =>
    alerts.filter((a) => a.riskcode === '3').map((a) => `${name}: ${a.alert}`),
  );
  expect(high, `high-risk alerts; reports in ${REPORTS}`).toEqual([]);
});
