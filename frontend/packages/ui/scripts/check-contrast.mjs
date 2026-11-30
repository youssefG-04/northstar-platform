// WCAG contrast for every allowed token pair (DESIGN_SYSTEM §2; ACCEPTANCE_CRITERIA accessibility). Exit 1 on failure.
import { contrast, flatten, load } from './tokens-lib.mjs';

const pairs = load('contrast-pairs');
let fails = 0;
let total = 0;
for (const mode of ['light', 'dark']) {
  const colors = Object.fromEntries(flatten(load(`color.${mode}`)).map(([p, v]) => [p.replace(/^color\./, ''), v]));
  const lightNames = Object.keys(
    Object.fromEntries(flatten(load('color.light')).map(([p]) => [p.replace(/^color\./, ''), 1])),
  );
  const missing = lightNames.filter((n) => !(n in colors));
  if (missing.length) {
    console.error(`FAIL ${mode}: tokens missing in this theme: ${missing.join(', ')}`);
    fails += missing.length;
  }
  for (const [fg, bg, min] of pairs[mode]) {
    total += 1;
    if (!(fg in colors) || !(bg in colors)) {
      console.error(`FAIL ${mode} ${fg}/${bg}: unknown token`);
      fails += 1;
      continue;
    }
    const ratio = contrast(colors[fg], colors[bg]);
    const ok = ratio >= min;
    if (!ok) fails += 1;
    console.log(
      `${ok ? 'PASS' : 'FAIL'} ${ratio.toFixed(2).padStart(5)} (min ${min}) ${mode[0].toUpperCase()} ${fg}/${bg}`,
    );
  }
}
console.log(`${total - fails}/${total} pairs pass`);
process.exit(fails ? 1 : 0);
