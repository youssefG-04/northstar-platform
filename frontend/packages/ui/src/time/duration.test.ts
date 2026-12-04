import { describe, expect, it } from 'vitest';

import { formatDuration, parseDuration } from './duration';

describe('parseDuration', () => {
  it('reads the ways people type time', () => {
    expect(parseDuration('1:30')).toBe(90);
    expect(parseDuration('1.5')).toBe(90);
    expect(parseDuration('1,25')).toBe(75);
    expect(parseDuration('2')).toBe(120);
    expect(parseDuration('2h')).toBe(120);
    expect(parseDuration('45m')).toBe(45);
    expect(parseDuration('2h 30m')).toBe(150);
    expect(parseDuration('  ')).toBe(0);
  });

  it('reads Arabic digits and units', () => {
    expect(parseDuration('١:٣٠')).toBe(90);
    expect(parseDuration('١٫٥')).toBe(90);
    expect(parseDuration('٢ س ١٥ د')).toBe(135);
  });

  it('refuses what is not a duration or longer than a day', () => {
    expect(parseDuration('abc')).toBeNull();
    expect(parseDuration('1:75')).toBeNull();
    expect(parseDuration('25')).toBeNull();
    expect(parseDuration('-1')).toBeNull();
  });

  it('reads longer periods when a higher limit is given', () => {
    expect(parseDuration('37:30', 10_080)).toBe(2250);
    expect(parseDuration('120:00', 10_080)).toBe(7200);
    expect(parseDuration('169', 10_080)).toBeNull();
  });
});

describe('formatDuration', () => {
  it('writes hours and minutes in the reader digits', () => {
    expect(formatDuration(90, 'en')).toBe('1:30');
    expect(formatDuration(605, 'en')).toBe('10:05');
    expect(formatDuration(90, 'ar')).toBe('١:٣٠');
    expect(formatDuration(0, 'en', true)).toBe('');
    expect(formatDuration(0, 'en')).toBe('0:00');
  });
});
