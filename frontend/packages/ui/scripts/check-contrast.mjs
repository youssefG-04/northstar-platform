// WCAG contrast for every allowed token pair, in BOTH themes (DESIGN_SYSTEM §2). Exit 1 on failure.
// The two themes must define exactly the same roles, so no state exists in one theme only.
import { contrast, flatten, load } from './tokens-lib.mjs';

const themes = Object.fromEntries(
  ['light', 'dark'].map((mode) => [
    mode,
    Object.fromEntries(flatten(load(`color.${mode}`)).map(([path, value]) => [path.replace(/^color\./, ''), value])),
  ]),
);
let fails = 0;
let total = 0;
const [lightKeys, darkKeys] = [Object.keys(themes.light), Object.keys(themes.dark)];
for (const [mode, missing] of [
  ['dark', lightKeys.filter((k) => !darkKeys.includes(k))],
  ['light', darkKeys.filter((k) => !lightKeys.includes(k))],
]) {
  for (const key of missing) {
    console.error(`FAIL role ${key} is missing in the ${mode} theme`);
    fails += 1;
  }
}
for (const mode of ['light', 'dark']) {
  for (const [fg, bg, min] of load('contrast-pairs').pairs) {
    total += 1;
    const colors = themes[mode];
    if (!(fg in colors) || !(bg in colors)) {
      console.error(`FAIL ${mode} ${fg}/${bg}: unknown token`);
      fails += 1;
      continue;
    }
    const ratio = contrast(colors[fg], colors[bg]);
    if (ratio < min) fails += 1;
    console.log(
      `${ratio >= min ? 'PASS' : 'FAIL'} ${ratio.toFixed(2).padStart(5)} (min ${min}) ${mode[0].toUpperCase()} ${fg}/${bg}`,
    );
  }
}
console.log(`${total - Math.min(fails, total)}/${total} pairs pass in both themes`);
process.exit(fails ? 1 : 0);
