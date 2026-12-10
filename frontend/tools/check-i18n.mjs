// G-PR-13: no missing translation keys, for each app's catalogue (the staff app's, and the client portal's own). en and
// ar have the same keys, no empty values, the same placeholders, and every key is used (dynamic families are declared
// below). Exit 1 on any problem.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

const ROOT = new URL('..', import.meta.url).pathname;
// Families built from server values, e.g. t(`members.type.${value}`) or t(`crm.error.${code}`).
const STAFF_DYNAMIC = [
  // the automations settings, t(`automations.${key}`) and its .what and .who
  ...[
    'deadline_risk',
    'timesheet_reminders',
    'budget_thresholds',
    'overdue_invoices',
    'renewal_reminders',
    'stale_deals',
  ].map((k) => `automations.${k}`),
  'insights.reason.',
  'portalUsers.status.',
  'clientReview.status.',
  'billing.owed.',
  'billing.pay.method.',
  'expenses.category.',
  'expenses.status.',
  'einvoice.kind.',
  'einvoice.status.',
  // registration fields, t(`einvoice.${name}`)
  ...['activity_code', 'item_code', 'branch', 'governorate', 'city', 'street', 'building'].map((f) => `einvoice.${f}`),
  'members.type.',
  'time.status.',
  'members.status.',
  'clients.lifecycle.',
  'contact.channel.',
  'crm.error.',
  'commercial.unit.',
  'commercial.status.',
  'agreements.kind.',
  'agreements.rollover.',
  'people.type.',
  'people.mode.',
  'people.level.',
  'people.period.',
  'peopleSettings.skill.',
  'peopleSettings.position.',
  'peopleSettings.seniority.',
  'calendar.day.',
  'approvals.status.',
  'approvals.decision.',
  'approvals.tab.',
  'chains.rule.',
  'leave.legal.',
  'sales.kind.',
  'activity.kind.',
  'lead.status.',
  'settings.outcome.',
  'settings.entity.',
  'settings.kind.',
  'task.status.',
  'task.priority.',
  'project.status.',
  'project.tab.',
  'deliverable.status.',
  'deliverables.decision.',
  'campaign.status.',
  'risk.severity.',
  'fieldKind.',
  'tasks.view.',
  'tasks.moveTo.',
  'gantt.zoom.',
  'calendar.kind.',
  'billing.status.',
  'billing.exception.',
  'billing.issue.',
  'billing.kind.',
  'agreements.billingHelp.',
];
// The portal's families: t(`status.${status}`) and the like.
const PORTAL_DYNAMIC = [
  'status.',
  'kind.',
  'invoice.status.',
  'statement.kind.',
  'approval.decided.',
  'invitation.password_',
];
const placeholders = (text) =>
  // ICU arguments only: a plural or select branch (`other {Comments}`) is text, not an argument
  [...new Set([...text.matchAll(/(?<!(?:=\d+|\b(?:zero|one|two|few|many|other))\s*)\{(\w+)[,}]/g)].map((m) => m[1]))]
    .sort()
    .join(',');
const read = (dir) => {
  let source = '';
  const walk = (path) => {
    for (const name of readdirSync(path)) {
      if (['node_modules', 'dist'].includes(name)) continue;
      const child = join(path, name);
      if (statSync(child).isDirectory()) walk(child);
      else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) source += readFileSync(child, 'utf8');
    }
  };
  walk(join(ROOT, dir));
  return source;
};
const problems = [];
const check = (name, folder, dirs, dynamic) => {
  const load = (l) => JSON.parse(readFileSync(join(ROOT, folder, `${l}.json`), 'utf8'));
  const en = load('en');
  const ar = load('ar');
  const keys = new Set([...Object.keys(en), ...Object.keys(ar)]);
  for (const key of keys) {
    if (!(key in en)) problems.push(`${name}: missing in en: ${key}`);
    if (!(key in ar)) problems.push(`${name}: missing in ar: ${key}`);
    if (key in en && key in ar) {
      if (!en[key].trim() || !ar[key].trim()) problems.push(`${name}: empty value: ${key}`);
      if (placeholders(en[key]) !== placeholders(ar[key])) problems.push(`${name}: placeholders differ: ${key}`);
    }
  }
  const source = dirs.map(read).join('\n');
  for (const k of keys) {
    if (!source.includes(`'${k}'`) && !dynamic.some((p) => k.startsWith(p))) problems.push(`${name}: unused key: ${k}`);
  }
  console.log(`${name}: ${keys.size} keys in en and ar`);
};
check('staff', 'packages/i18n/messages', ['apps/staff', 'packages'], STAFF_DYNAMIC);
check('portal', 'apps/portal/src/messages', ['apps/portal', 'packages/ui', 'packages/auth'], PORTAL_DYNAMIC);
problems.forEach((p) => console.error(p));
console.log(`${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
