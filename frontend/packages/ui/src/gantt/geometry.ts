/**
 * Gantt geometry (FRONTEND_COMPONENT_SPECIFICATION §2.8, ADR-0026). Pure functions, so the layout is tested
 * without a browser. Dates are ISO calendar days ("2026-11-16"), counted as whole UTC days; bars include both their
 * first and last day. Time follows the reading direction: right to left in Arabic (UX_RESEARCH §3, U3 pending).
 */
import type { Direction } from '../charts/direction';

export type Zoom = 'week' | 'month' | 'quarter';
export const ZOOMS: readonly Zoom[] = ['week', 'month', 'quarter'];
export const PX_PER_DAY: Record<Zoom, number> = { week: 36, month: 12, quarter: 4 };

const DAY_MS = 86_400_000;

export function dayNumber(iso: string): number {
  return Math.floor(Date.parse(`${iso.slice(0, 10)}T00:00:00Z`) / DAY_MS);
}

export function isoOf(day: number): string {
  return new Date(day * DAY_MS).toISOString().slice(0, 10);
}

export function addDays(iso: string, days: number): string {
  return isoOf(dayNumber(iso) + days);
}

/** The days shown: whole months around everything dated (and today), with a little room at the end. */
export interface Range {
  first: number; // day number of the first column
  days: number;
}

export function rangeOf(dates: readonly string[], today: string): Range {
  const all = [...dates, today].map(dayNumber);
  const start = new Date(Math.min(...all) * DAY_MS);
  const end = new Date((Math.max(...all) + 14) * DAY_MS);
  const first = Date.UTC(start.getUTCFullYear(), start.getUTCMonth(), 1) / DAY_MS;
  const last = Date.UTC(end.getUTCFullYear(), end.getUTCMonth() + 1, 1) / DAY_MS; // exclusive
  return { first, days: last - first };
}

/** A span of whole days on screen; x is measured from the left edge whatever the direction. */
export function span(
  start: string,
  end: string,
  range: Range,
  px: number,
  dir: Direction,
): { x: number; width: number } {
  const from = dayNumber(start) - range.first;
  const to = dayNumber(end) - range.first + 1;
  const width = Math.max(to - from, 1) * px;
  const x = dir === 'rtl' ? (range.days - to) * px : from * px;
  return { x, width };
}

/** The centre of one day on screen (milestones, the today line). */
export function centreOf(day: string, range: Range, px: number, dir: Direction): number {
  const { x, width } = span(day, day, range, px, dir);
  return x + width / 2;
}

/** Where a pointer drag of `dx` pixels lands, in whole days along time (mirrored in RTL). */
export function dragDays(dx: number, px: number, dir: Direction): number {
  const days = Math.round((dir === 'rtl' ? -dx : dx) / px);
  return Object.is(days, -0) ? 0 : days;
}

export type DragMode = 'move' | 'start' | 'end';

/** New dates after a drag; resizing never crosses the other end. */
export function moved(start: string, end: string, mode: DragMode, days: number): { start: string; end: string } {
  if (mode === 'move') return { start: addDays(start, days), end: addDays(end, days) };
  if (mode === 'start') {
    const next = Math.min(dayNumber(start) + days, dayNumber(end));
    return { start: isoOf(next), end };
  }
  const next = Math.max(dayNumber(end) + days, dayNumber(start));
  return { start, end: isoOf(next) };
}

export interface Tick {
  day: number; // day number where the period starts
  days: number; // its length (clipped to the range)
  date: Date;
}

function clip(range: Range, from: number, to: number): Tick {
  const a = Math.max(from, range.first);
  const b = Math.min(to, range.first + range.days);
  return { day: a, days: b - a, date: new Date(a * DAY_MS) };
}

/** Header periods: months above (years at quarter zoom); below, days, weeks of the month, or months. */
export function ticks(range: Range, zoom: Zoom): { major: Tick[]; minor: Tick[] } {
  const end = range.first + range.days;
  const months: Tick[] = [];
  const years: Tick[] = [];
  for (let d = range.first; d < end;) {
    const date = new Date(d * DAY_MS);
    const next = Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1) / DAY_MS;
    months.push(clip(range, d, next));
    d = next;
  }
  for (let d = range.first; d < end;) {
    const date = new Date(d * DAY_MS);
    const next = Date.UTC(date.getUTCFullYear() + 1, 0, 1) / DAY_MS;
    years.push(clip(range, d, next));
    d = next;
  }
  if (zoom === 'quarter') return { major: years, minor: months };
  if (zoom === 'week') {
    const days = Array.from({ length: range.days }, (_, i) => clip(range, range.first + i, range.first + i + 1));
    return { major: months, minor: days };
  }
  // month zoom: the 1st, 8th, 15th, 22nd and 29th of each month
  const weeks: Tick[] = [];
  for (const m of months) {
    for (let d = m.day; d < m.day + m.days; d += 7) weeks.push(clip(range, d, Math.min(d + 7, m.day + m.days)));
  }
  return { major: months, minor: weeks };
}

export interface Dated {
  id: string;
  start?: string | null | undefined;
  end?: string | null | undefined;
  dependsOn?: readonly string[] | undefined;
}

/**
 * Dependency violations (D-4, shown, never fixed): a task that starts on or before the last day of something it
 * depends on. Returns, per task, the ids it conflicts with.
 */
export function violations(items: readonly Dated[]): Map<string, string[]> {
  const byId = new Map(items.map((i) => [i.id, i]));
  const found = new Map<string, string[]>();
  for (const item of items) {
    const begins = item.start ?? item.end;
    if (!begins) continue;
    const clashes = (item.dependsOn ?? []).filter((id) => {
      const before = byId.get(id)?.end;
      return before != null && dayNumber(begins) <= dayNumber(before);
    });
    if (clashes.length) found.set(item.id, clashes);
  }
  return found;
}

/** The elbow path of a dependency arrow from the end of one bar to the start of another. */
export function arrowPath(
  from: { x: number; width: number; y: number },
  to: { x: number; width: number; y: number },
  dir: Direction,
): string {
  const step = 8;
  const forward = dir === 'rtl' ? -1 : 1;
  const x1 = dir === 'rtl' ? from.x : from.x + from.width;
  const x2 = dir === 'rtl' ? to.x + to.width : to.x;
  const out = x1 + forward * step;
  const into = x2 - forward * step;
  if ((into - out) * forward >= 0) return `M${x1},${from.y} H${out} V${to.y} H${x2}`;
  const middle = (from.y + to.y) / 2; // the target starts earlier: go round
  return `M${x1},${from.y} H${out} V${middle} H${into} V${to.y} H${x2}`;
}
