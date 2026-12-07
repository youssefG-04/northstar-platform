// G-PR-13: no missing translation keys. en and ar have the same keys, no empty values, the same placeholders, and
// every key is used (dynamic families are declared below). Exit 1 on any problem.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join } from 'node:path';

const ROOT = new URL('..', import.meta.url).pathname;
const load = (l) => JSON.parse(readFileSync(join(ROOT, 'packages/i18n/messages', `${l}.json`), 'utf8'));
const en = load('en');
const ar = load('ar');
// Families built from server values, e.g. t(`members.type.${value}`) or t(`crm.error.${code}`).
const DYNAMIC_PREFIXES = [
  'einvoice.kind.',
  'einvoice.status.',
  // registration fields, t(`einvoice.${name}`)
  ...['activity_code', 'item_code', 'branch', 'governorate', 'city', 'street', 'building'].map((f) => `einvoice.${f}`),
  'expenses.category.',
  'expenses.status.',
  'billing.owed.',
  'billing.pay.method.',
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
const problems = [];
const keys = new Set([...Object.keys(en), ...Object.keys(ar)]);
const placeholders = (text) =>
  [...text.matchAll(/\{(\w+)[,}]/g)]
    .map((m) => m[1])
    .sort()
    .join(',');
for (const key of keys) {
  if (!(key in en)) problems.push(`missing in en: ${key}`);
  if (!(key in ar)) problems.push(`missing in ar: ${key}`);
  if (key in en && key in ar) {
    if (!en[key].trim() || !ar[key].trim()) problems.push(`empty value: ${key}`);
    if (placeholders(en[key]) !== placeholders(ar[key])) problems.push(`placeholders differ: ${key}`);
  }
}
let source = '';
const walk = (dir) => {
  for (const name of readdirSync(dir)) {
    if (['node_modules', 'dist'].includes(name)) continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path);
    else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) source += readFileSync(path, 'utf8');
  }
};
['apps', 'packages'].forEach((d) => walk(join(ROOT, d)));
const unused = [...keys].filter((k) => !source.includes(`'${k}'`) && !DYNAMIC_PREFIXES.some((p) => k.startsWith(p)));
unused.forEach((k) => problems.push(`unused key: ${k}`));
problems.forEach((p) => console.error(p));
console.log(`${keys.size} keys in en and ar; ${problems.length} problems`);
process.exit(problems.length ? 1 : 0);
