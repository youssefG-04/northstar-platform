// Shared helpers for the token scripts. Tokens are DTCG JSON in ../tokens (DESIGN_SYSTEM §14: the source of truth).
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
export const load = (name) => {
  const file = name === 'contrast-pairs' ? `${name}.json` : `${name}.tokens.json`;
  return JSON.parse(readFileSync(join(ROOT, 'tokens', file), 'utf8'));
};

/** Flatten {a:{b:{$value}}} into [["a.b", value], ...]. */
export function flatten(tree, prefix = []) {
  const out = [];
  for (const [key, node] of Object.entries(tree)) {
    if (key.startsWith('$')) continue;
    if (node && typeof node === 'object' && '$value' in node) out.push([[...prefix, key].join('.'), node.$value]);
    else if (node && typeof node === 'object') out.push(...flatten(node, [...prefix, key]));
  }
  return out;
}

export const cssVar = (path) => `--ns-${path.replaceAll('.', '-')}`;

// WCAG 2.x relative luminance and contrast ratio.
export function hexToRgb(hex) {
  const h = hex.replace('#', '');
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
}
const toLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
export function luminance(hex) {
  const [r, g, b] = hexToRgb(hex).map(toLinear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
export const linearRgb = (hex) => hexToRgb(hex).map(toLinear);
