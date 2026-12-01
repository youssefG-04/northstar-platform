// Palette maths for check-palette.mjs and its golden tests (ADR-0027). Published methods, implemented here:
// OKLab (Ottosson 2020); colour-vision deficiency simulation (Machado, Oliveira & Fernandes 2009, severity 1.0) applied
// in LINEAR RGB, as the model is defined (culori applies it to gamma-encoded sRGB, which overstates separation).
import { contrast, linearRgb } from './tokens-lib.mjs';

export const BAND = { light: [0.43, 0.77], dark: [0.48, 0.67] };
export const CHROMA_FLOOR = 0.1;
export const CVD_PASS = 8;
export const CVD_FLOOR = 6;
export const NORMAL_FLOOR = 15;
export const MACHADO = {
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
export const mul = (m, v) => m.map((row) => Math.min(1, Math.max(0, row[0] * v[0] + row[1] * v[1] + row[2] * v[2])));
export function oklab([r, g, b]) {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}
export const dE = (a, b) => 100 * Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** Worst adjacent-pair separation (dE x100) under a simulation (null = normal vision). */
export function worstAdjacent(hexes, kind) {
  const lin = hexes.map(linearRgb);
  const view = (rgb) => oklab(kind ? mul(MACHADO[kind], rgb) : rgb);
  return Math.min(...lin.slice(1).map((rgb, i) => dE(view(lin[i]), view(rgb))));
}

export function lowContrast(hexes, surface) {
  return hexes.map((h) => [h, contrast(h, surface)]).filter(([, r]) => r < 3);
}
