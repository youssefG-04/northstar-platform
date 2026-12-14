import { describe, expect, it } from 'vitest';

import { arabicPunctuation, argumentsOf, completePlurals, sameArguments, writtenInArabic } from './checks';
import { CATALOGS } from './testing';

/** Arabic values meant to stay as they are: the language switch names English, a colour code, an empty mark. */
const NOT_ARABIC = ['shell.language.switchTo', 'portalBrand.accentPlaceholder', 'ai.change.none'];

describe('the shared catalogues (ACCEPTANCE_CRITERIA §3, Localization)', () => {
  it('reads the arguments of a message at every depth', () => {
    const args = argumentsOf('{count, plural, =0 {None} one {# of {total}} other {# of {total}}} by {name}');
    expect(args.map((a) => a.name)).toEqual(['count', 'total', 'total', 'name']);
    expect(args[0]?.branches).toEqual(['=0', 'one', 'other']);
  });

  it('gives every message the same arguments in English and Arabic', () => {
    expect(sameArguments(CATALOGS.en, CATALOGS.ar)).toEqual([]);
  });

  it('gives every Arabic plural all six Arabic categories', () => {
    expect(completePlurals(CATALOGS.ar)).toEqual([]);
  });

  it('writes Arabic in Arabic, with Arabic punctuation', () => {
    expect(writtenInArabic(CATALOGS.ar, NOT_ARABIC)).toEqual([]);
    expect(arabicPunctuation(CATALOGS.ar)).toEqual([]);
  });
});
