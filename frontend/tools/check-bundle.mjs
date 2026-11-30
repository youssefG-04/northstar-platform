// Performance budget (FRONTEND_ARCHITECTURE §10): initial JavaScript of the staff shell <= 250 KB gzip.
// Initial = the entry script plus every chunk it modulepreloads. Run after `pnpm --filter @northstar/staff build`.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const DIST = new URL('../apps/staff/dist/', import.meta.url).pathname;
const BUDGET_KB = 250;
const html = readFileSync(join(DIST, 'index.html'), 'utf8');
const files = [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map((m) => m[1]);
let total = 0;
for (const file of files) {
  const size = gzipSync(readFileSync(join(DIST, file))).length;
  total += size;
  console.log(`${(size / 1024).toFixed(1).padStart(7)} KB  ${file}`);
}
const kb = total / 1024;
console.log(`initial JavaScript ${kb.toFixed(1)} KB gzip (budget ${BUDGET_KB} KB)`);
process.exit(files.length && kb <= BUDGET_KB ? 0 : 1);
