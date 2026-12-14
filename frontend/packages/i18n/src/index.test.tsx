import { describe, expect, it } from 'vitest';

import { loadCatalog } from './index';
import { CATALOGS, formatters as makeFormatters } from './testing';

describe('i18n', () => {
  it('has the same keys in English and Arabic', () => {
    expect(Object.keys(CATALOGS.ar).sort()).toEqual(Object.keys(CATALOGS.en).sort());
  });

  it('formats money with Arabic-Indic digits by default in Arabic and Western digits on request', () => {
    expect(makeFormatters('ar').money(8971800, 'EGP')).toMatch(/٨٩٬٧١٨٫٠٠/);
    expect(makeFormatters('ar', 'latn').money(8971800, 'EGP')).toMatch(/89,718\.00/);
    expect(makeFormatters('en').money(8971800, 'EGP')).toMatch(/89,718\.00/);
  });

  it('downloads the catalogue of the language in use', async () => {
    expect(await loadCatalog('ar')).toEqual(CATALOGS.ar);
  });

  it('writes a number given to a plain value in the language’s digits, and leaves plurals their number', () => {
    expect(makeFormatters('ar').t('billing.line', { n: 2 })).toBe('البند ٢');
    expect(makeFormatters('ar', 'latn').t('billing.line', { n: 2 })).toBe('البند 2');
    expect(makeFormatters('en').t('onboarding.stepOf', { n: 1, total: 4, name: 'Brand' })).toBe('Step 1 of 4: Brand');
    expect(makeFormatters('ar').t('grid.rows', { count: 11 })).toMatch(/١١/);
  });

  it('uses Arabic plural categories', () => {
    const { t } = makeFormatters('ar', 'latn');
    expect(t('grid.rows', { count: 0 })).not.toEqual(t('grid.rows', { count: 2 }));
    expect(t('grid.rows', { count: 2 })).not.toEqual(t('grid.rows', { count: 11 }));
  });
});
