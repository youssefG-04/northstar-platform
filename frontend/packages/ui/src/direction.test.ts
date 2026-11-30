import { describe, expect, it } from 'vitest';
import { directionFor } from './direction';

describe('directionFor', () => {
  it('returns rtl for Arabic and ltr for English', () => {
    expect(directionFor('ar')).toBe('rtl');
    expect(directionFor('en')).toBe('ltr');
  });
});
