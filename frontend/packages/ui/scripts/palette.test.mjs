// Golden tests for the palette checker (ADR-0027): a changed matrix, colour space or formula fails CI.
import { describe, expect, it } from 'vitest';

import { MACHADO, lowContrast, worstAdjacent } from './palette-lib.mjs';
import { load } from './tokens-lib.mjs';

const series = (mode) => Object.values(load('chart').chart.series[mode]).map((t) => t.$value);

describe('palette checker', () => {
  it('uses the published Machado et al. (2009) matrices for severity 1.0', () => {
    expect(MACHADO.protan).toEqual([
      [0.152286, 1.052583, -0.204868],
      [0.114503, 0.786281, 0.099216],
      [-0.003882, -0.048116, 1.051998],
    ]);
    expect(MACHADO.deutan).toEqual([
      [0.367322, 0.860646, -0.227968],
      [0.280085, 0.672501, 0.047413],
      [-0.01182, 0.04294, 0.968881],
    ]);
    expect(MACHADO.tritan).toEqual([
      [1.255528, -0.076749, -0.178779],
      [-0.078411, 0.930809, 0.147602],
      [0.004733, 0.691367, 0.3039],
    ]);
  });

  it('reproduces the figures published in DESIGN_SYSTEM §8', () => {
    const round = (n) => Math.round(n * 10) / 10;
    expect(round(worstAdjacent(series('light'), 'protan'))).toBe(9.1);
    expect(round(worstAdjacent(series('light'), null))).toBe(19.6);
    expect(round(worstAdjacent(series('dark'), 'protan'))).toBe(8.4);
    expect(round(worstAdjacent(series('dark'), null))).toBe(19.3);
    expect(lowContrast(series('light'), '#FFFFFF').map(([hex]) => hex)).toEqual(['#1baf7a', '#eda100', '#e87ba4']);
  });

  it('simulates in linear RGB: identical colours stay identical, red and green collapse for deuteranopia', () => {
    expect(worstAdjacent(['#2a78d6', '#2a78d6'], 'deutan')).toBe(0);
    expect(worstAdjacent(['#d62728', '#2ca02c'], 'deutan')).toBeLessThan(
      worstAdjacent(['#d62728', '#2ca02c'], null) / 2,
    );
  });
});
