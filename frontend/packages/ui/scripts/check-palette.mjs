// Categorical chart palette validator (DESIGN_SYSTEM §8). Our own implementation of the published methods:
//   OKLab/OKLCH (Ottosson 2020), colour-vision-deficiency simulation (Machado, Oliveira & Fernandes 2009, severity 1.0),
//   WCAG contrast. Checks per mode, against the chart surface:
//   1 lightness band (OKLCH L)  2 chroma floor (OKLCH C)  3 adjacent-pair separation under protan/deutan (dE x100)
//   4 normal-vision adjacent separation  5 contrast of each mark vs surface (WARN only: requires direct labels/table).
import { flatten, linearRgb, load } from './tokens-lib.mjs';
import {
  BAND,
  CHROMA_FLOOR,
  CVD_FLOOR,
  CVD_PASS,
  NORMAL_FLOOR,
  lowContrast,
  oklab,
  worstAdjacent,
} from './palette-lib.mjs';

const chart = load('chart').chart;
const surfaces = {
  light: Object.fromEntries(flatten(load('color.light')))['color.bg.surface'],
  dark: Object.fromEntries(flatten(load('color.dark')))['color.bg.surface'],
};
let failed = false;
for (const mode of ['light', 'dark']) {
  const hexes = Object.values(chart.series[mode]).map((t) => t.$value);
  const lab = hexes.map(linearRgb).map(oklab);
  const rows = [];
  const fail = (msg) => {
    failed = true;
    rows.push(`FAIL ${msg}`);
  };
  lab.forEach(([L, a, b], i) => {
    const C = Math.hypot(a, b);
    if (L < BAND[mode][0] || L > BAND[mode][1])
      fail(`slot ${i + 1} ${hexes[i]} lightness ${L.toFixed(3)} outside ${BAND[mode]}`);
    if (C < CHROMA_FLOOR) fail(`slot ${i + 1} ${hexes[i]} chroma ${C.toFixed(3)} < ${CHROMA_FLOOR}`);
  });
  const worst = (kind) => worstAdjacent(hexes, kind);
  for (const kind of ['protan', 'deutan']) {
    const w = worst(kind);
    if (w < CVD_FLOOR) fail(`${kind} worst adjacent dE ${w.toFixed(1)} < ${CVD_FLOOR}`);
    else
      rows.push(
        `${w >= CVD_PASS ? 'PASS' : 'WARN'} ${kind} worst adjacent dE ${w.toFixed(1)}${w >= CVD_PASS ? '' : ' (needs secondary encoding)'}`,
      );
  }
  rows.push(`INFO tritan worst adjacent dE ${worst('tritan').toFixed(1)}`);
  const normal = worst(null);
  if (normal < NORMAL_FLOOR) fail(`normal-vision worst adjacent dE ${normal.toFixed(1)} < ${NORMAL_FLOOR}`);
  else rows.push(`PASS normal-vision worst adjacent dE ${normal.toFixed(1)}`);
  const low = lowContrast(hexes, surfaces[mode]);
  rows.push(
    low.length
      ? `WARN contrast < 3:1 vs ${surfaces[mode]}: ${low.map(([h, r]) => `${h} ${r.toFixed(2)}`).join(', ')} -> direct labels + table view required`
      : `PASS contrast >= 3:1 vs ${surfaces[mode]}`,
  );
  console.log(`[${mode}]\n  ${rows.join('\n  ')}`);
}
process.exit(failed ? 1 : 0);
