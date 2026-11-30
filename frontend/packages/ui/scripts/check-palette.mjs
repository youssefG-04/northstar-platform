// Categorical chart palette validator (DESIGN_SYSTEM §8). Our own implementation of the published methods:
//   OKLab/OKLCH (Ottosson 2020), colour-vision-deficiency simulation (Machado, Oliveira & Fernandes 2009, severity 1.0),
//   WCAG contrast. Checks per mode, against the chart surface:
//   1 lightness band (OKLCH L)  2 chroma floor (OKLCH C)  3 adjacent-pair separation under protan/deutan (dE x100)
//   4 normal-vision adjacent separation  5 contrast of each mark vs surface (WARN only: requires direct labels/table).
import { contrast, flatten, linearRgb, load } from './tokens-lib.mjs';

const BAND = { light: [0.43, 0.77], dark: [0.48, 0.67] };
const CHROMA_FLOOR = 0.1;
const CVD_PASS = 8;
const CVD_FLOOR = 6;
const NORMAL_FLOOR = 15;
const MACHADO = {
  protan: [
    [0.152286, 1.052583, -0.204868],
    [0.114503, 0.786281, 0.099216],
    [-0.003882, -0.048116, 1.051998],
  ],
  deutan: [
    [0.367322, 0.860646, -0.227968],
    [0.280085, 0.672501, 0.047413],
    [-0.01182, 0.04294, 0.968881],
  ],
  tritan: [
    [1.255528, -0.076749, -0.178779],
    [-0.078411, 0.930809, 0.147602],
    [0.004733, 0.691367, 0.3039],
  ],
};
const mul = (m, v) => m.map((row) => Math.min(1, Math.max(0, row[0] * v[0] + row[1] * v[1] + row[2] * v[2])));
function oklab([r, g, b]) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}
const dE = (a, b) => 100 * Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

const chart = load('chart').chart;
const surfaces = {
  light: Object.fromEntries(flatten(load('color.light')))['color.bg.surface'],
  dark: Object.fromEntries(flatten(load('color.dark')))['color.bg.surface'],
};
let failed = false;
for (const mode of ['light', 'dark']) {
  const hexes = chart.categorical[mode].map((t) => t.$value);
  const lin = hexes.map(linearRgb);
  const lab = lin.map(oklab);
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
  const adjacent = hexes.slice(1).map((_, i) => [i, i + 1]);
  const worst = (kind) =>
    Math.min(
      ...adjacent.map(([i, j]) =>
        dE(oklab(kind ? mul(MACHADO[kind], lin[i]) : lin[i]), oklab(kind ? mul(MACHADO[kind], lin[j]) : lin[j])),
      ),
    );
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
  const low = hexes.map((h) => [h, contrast(h, surfaces[mode])]).filter(([, r]) => r < 3);
  rows.push(
    low.length
      ? `WARN contrast < 3:1 vs ${surfaces[mode]}: ${low.map(([h, r]) => `${h} ${r.toFixed(2)}`).join(', ')} -> direct labels + table view required`
      : `PASS contrast >= 3:1 vs ${surfaces[mode]}`,
  );
  console.log(`[${mode}]\n  ${rows.join('\n  ')}`);
}
process.exit(failed ? 1 : 0);
