// Performance budgets (FRONTEND_ARCHITECTURE §10): initial JavaScript of the staff shell <= 250 KB gzip, of the client
// portal <= 150 KB. Initial = the entry script plus every chunk it modulepreloads. Run after both apps are built.
// The portal must also carry none of the staff app's messages (SOD-8: no internal strings ship to clients).
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { gzipSync } from 'node:zlib';

const ROOT = new URL('..', import.meta.url).pathname;
let ok = true;
for (const [app, budget] of [
  ['staff', 250],
  ['portal', 150],
]) {
  const dist = join(ROOT, 'apps', app, 'dist');
  const html = readFileSync(join(dist, 'index.html'), 'utf8');
  const files = [...html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.js)"/g)].map((m) => m[1]);
  let total = 0;
  for (const file of files) {
    const size = gzipSync(readFileSync(join(dist, file))).length;
    total += size;
    console.log(`${(size / 1024).toFixed(1).padStart(7)} KB  ${app}/${file}`);
  }
  const kb = total / 1024;
  console.log(`${app}: initial JavaScript ${kb.toFixed(1)} KB gzip (budget ${budget} KB)`);
  ok &&= files.length > 0 && kb <= budget;
}
const staff = JSON.parse(readFileSync(join(ROOT, 'packages/i18n/messages/en.json'), 'utf8'));
const portal = JSON.parse(readFileSync(join(ROOT, 'apps/portal/src/messages/en.json'), 'utf8'));
const internal = Object.keys(staff).filter((k) => !(k in portal));
const assets = join(ROOT, 'apps/portal/dist/assets');
for (const name of readdirSync(assets).filter((n) => n.endsWith('.js'))) {
  const code = readFileSync(join(assets, name), 'utf8');
  const leaked = internal.filter((k) => code.includes(`"${k}"`));
  if (leaked.length) {
    console.log(`portal/${name} carries staff messages: ${leaked.slice(0, 5).join(', ')}`);
    ok = false;
  }
}
process.exit(ok ? 0 : 1);
