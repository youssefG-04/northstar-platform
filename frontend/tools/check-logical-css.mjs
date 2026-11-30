// RTL rule 1 (DESIGN_SYSTEM §12): stylesheets use logical properties only. Exit 1 on any physical property.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';

const ROOT = new URL('..', import.meta.url).pathname;
const PHYSICAL =
  /\b(margin|padding|border)-(left|right)\b|(^|[\s;{])(left|right)\s*:|text-align\s*:\s*(left|right)|float\s*:\s*(left|right)/m;
const files = [];
const walk = (dir) => {
  for (const name of readdirSync(dir)) {
    if (['node_modules', 'dist', 'test-results', 'playwright-report'].includes(name)) continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) walk(path);
    else if (name.endsWith('.css') && name !== 'tokens.css') files.push(path);
  }
};
['apps', 'packages'].forEach((d) => walk(join(ROOT, d)));
let bad = 0;
for (const file of files) {
  readFileSync(file, 'utf8')
    .split('\n')
    .forEach((line, i) => {
      if (PHYSICAL.test(line)) {
        bad += 1;
        console.error(`${relative(ROOT, file)}:${i + 1}: physical property: ${line.trim()}`);
      }
    });
}
console.log(`${files.length} stylesheets checked, ${bad} physical properties`);
process.exit(bad ? 1 : 0);
