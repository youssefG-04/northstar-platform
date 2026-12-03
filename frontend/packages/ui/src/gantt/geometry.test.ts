import { describe, expect, it } from 'vitest';

import { addDays, arrowPath, centreOf, dragDays, moved, rangeOf, span, ticks, violations } from './geometry';

describe('gantt geometry', () => {
  const range = rangeOf(['2026-11-16', '2026-11-24'], '2026-11-20');

  it('shows whole months around the dates and today, with room after the last date', () => {
    expect(range.first).toBe(Date.UTC(2026, 10, 1) / 86_400_000);
    expect(range.days).toBe(61); // November and December: 24 Nov + 14 days runs into December
  });

  it('places a bar on both of its days, left to right in English', () => {
    expect(span('2026-11-01', '2026-11-01', range, 10, 'ltr')).toEqual({ x: 0, width: 10 });
    expect(span('2026-11-16', '2026-11-24', range, 10, 'ltr')).toEqual({ x: 150, width: 90 });
  });

  it('mirrors time in Arabic: the first day is at the right edge', () => {
    expect(span('2026-11-01', '2026-11-01', range, 10, 'rtl')).toEqual({ x: 600, width: 10 });
    const ltr = span('2026-11-16', '2026-11-24', range, 10, 'ltr');
    const rtl = span('2026-11-16', '2026-11-24', range, 10, 'rtl');
    expect(rtl.x).toBe(range.days * 10 - ltr.x - ltr.width);
    expect(centreOf('2026-11-01', range, 10, 'rtl')).toBe(605);
  });

  it('turns a pointer drag into whole days along time', () => {
    expect(dragDays(29, 10, 'ltr')).toBe(3);
    expect(dragDays(29, 10, 'rtl')).toBe(-3); // dragging right goes back in time in Arabic
    expect(dragDays(-4, 10, 'ltr')).toBe(0);
  });

  it('moves a bar, and resizes either end without crossing the other', () => {
    expect(moved('2026-11-16', '2026-11-24', 'move', 2)).toEqual({ start: '2026-11-18', end: '2026-11-26' });
    expect(moved('2026-11-16', '2026-11-24', 'start', 20)).toEqual({ start: '2026-11-24', end: '2026-11-24' });
    expect(moved('2026-11-16', '2026-11-24', 'end', -20)).toEqual({ start: '2026-11-16', end: '2026-11-16' });
    expect(addDays('2026-12-31', 1)).toBe('2027-01-01');
  });

  it('flags a task that starts before something it depends on has ended (D-4: shown, never fixed)', () => {
    const found = violations([
      { id: 'brief', start: '2026-11-16', end: '2026-11-18' },
      { id: 'design', start: '2026-11-18', end: '2026-11-24', dependsOn: ['brief'] }, // same day: a clash
      { id: 'edit', start: '2026-11-19', end: '2026-11-24', dependsOn: ['brief'] },
      { id: 'undated', dependsOn: ['brief'] },
    ]);
    expect([...found]).toEqual([['design', ['brief']]]);
  });

  it('draws dependency arrows forward, or around when the target starts earlier', () => {
    const a = { x: 0, width: 50, y: 10 };
    const b = { x: 100, width: 50, y: 60 };
    expect(arrowPath(a, b, 'ltr')).toBe('M50,10 H58 V60 H100');
    expect(arrowPath(b, a, 'ltr')).toBe('M150,60 H158 V35 H-8 V10 H0');
    expect(arrowPath({ x: 100, width: 50, y: 10 }, { x: 0, width: 50, y: 60 }, 'rtl')).toBe('M100,10 H92 V60 H50');
  });

  it('labels days at week zoom, weeks of the month at month zoom, and months at quarter zoom', () => {
    expect(ticks(range, 'week').minor).toHaveLength(61);
    expect(ticks(range, 'month').minor.map((t) => t.date.getUTCDate())).toEqual([1, 8, 15, 22, 29, 1, 8, 15, 22, 29]);
    const quarter = ticks(range, 'quarter');
    expect(quarter.minor.map((t) => t.days)).toEqual([30, 31]);
    expect(quarter.major).toHaveLength(1);
  });
});
