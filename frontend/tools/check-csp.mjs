// ST-WEB-01: the edge enforces the policy the browser tests run under. The cell module's default must be the one
// frontend/tools/security-headers.mjs builds for cell storage, and no environment may override it. The nginx image
// (a cell without a CDN) sends the same policy.
import { readdirSync, readFileSync } from 'node:fs';

import { CELL_STORAGE, contentSecurityPolicy, HARDENING } from './security-headers.mjs';

const root = new URL('../../infra/tofu/', import.meta.url);
const variables = readFileSync(new URL('modules/cell/variables.tf', root), 'utf8');
const edge = readFileSync(new URL('modules/cell/edge.tf', root), 'utf8');
const found = variables.match(/variable "content_security_policy" \{[\s\S]*?default\s+=\s+"([^"]*)"/);
const problems = [];
if (!found) problems.push('modules/cell/variables.tf has no content_security_policy default');
else if (found[1] !== contentSecurityPolicy(CELL_STORAGE))
  problems.push(
    `the cell policy differs from security-headers.mjs:\n  ${found[1]}\n  ${contentSecurityPolicy(CELL_STORAGE)}`,
  );
if (!/header\s+=\s+"Content-Security-Policy"/.test(edge)) problems.push('the edge does not enforce the policy');
const overrides = readdirSync(root, { recursive: true })
  .filter((f) => String(f).endsWith('.tf') && !String(f).startsWith('modules/cell/'))
  .filter((f) => readFileSync(new URL(String(f), root), 'utf8').includes('content_security_policy'));
if (overrides.length) problems.push(`the policy is overridden in: ${overrides.join(', ')}`);
const nginx = readFileSync(new URL('../docker/nginx.conf', import.meta.url), 'utf8');
if (!nginx.includes(`add_header Content-Security-Policy "${contentSecurityPolicy(CELL_STORAGE)}" always;`))
  problems.push('docker/nginx.conf does not send the policy');
for (const [name, value] of Object.entries(HARDENING)) {
  if (!new RegExp(`header\\s+=\\s+"${name}"\\s+value\\s+=\\s+"${value.replace(/[()]/g, '\\$&')}"`).test(edge))
    problems.push(`the edge does not send ${name}: ${value}`);
  if (!new RegExp(`add_header ${name} "?${value.replace(/[()]/g, '\\$&')}"? always;`).test(nginx))
    problems.push(`docker/nginx.conf does not send ${name}: ${value}`);
}
if (problems.length) {
  console.error(problems.join('\n'));
  process.exit(1);
}
console.log(
  'content security policy: the edge and the nginx image enforce the policy and headers the browser tests run under',
);
