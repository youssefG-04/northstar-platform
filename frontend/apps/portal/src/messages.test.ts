import { arabicPunctuation, completePlurals, sameArguments, writtenInArabic } from '@northstar/i18n/testing';
import { describe, expect, it } from 'vitest';

import ar from './messages/ar.json';
import en from './messages/en.json';

describe("the portal's catalogues (ACCEPTANCE_CRITERIA §3, Localization)", () => {
  it('give every message the same arguments in English and Arabic', () => {
    expect(sameArguments(en, ar)).toEqual([]);
  });

  it('give every Arabic plural all six Arabic categories, in Arabic words and punctuation', () => {
    expect(completePlurals(ar)).toEqual([]);
    expect(writtenInArabic(ar, ['language.switchTo'])).toEqual([]);
    expect(arabicPunctuation(ar)).toEqual([]);
  });
});
