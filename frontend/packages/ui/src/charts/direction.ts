/**
 * Adaptive RTL for charts (ADR-0025, user decision 7). A chart declares what its horizontal axis MEANS; the
 * direction follows from that, not from the UI language alone.
 *
 *   category  reading order carries meaning -> mirrored in RTL
 *   time      per chart: 'reading' (default; right -> left in Arabic, confirmed by U3) or 'left-to-right'
 *             (comparisons with LTR sources), which shows an arrow cue in an RTL UI
 *   value     never inverted (values increase upward / outward)
 *   scatter   two quantitative axes -> never mirrored
 * The value axis sits at the origin of the horizontal axis (where the data starts).
 */
export type HorizontalSemantics = 'category' | 'time' | 'scatter';
export type TimeDirection = 'reading' | 'left-to-right';
export type Direction = 'ltr' | 'rtl';

export function horizontalDirection(
  semantics: HorizontalSemantics,
  uiDirection: Direction,
  timeDirection: TimeDirection = 'reading',
): Direction {
  if (semantics === 'scatter') return 'ltr';
  if (semantics === 'time' && timeDirection === 'left-to-right') return 'ltr';
  return uiDirection;
}

/** Range for a horizontal scale: reversed when the axis runs right to left. */
export function horizontalRange(width: number, direction: Direction): [number, number] {
  return direction === 'rtl' ? [width, 0] : [0, width];
}

export function valueAxisSide(direction: Direction): 'left' | 'right' {
  return direction === 'rtl' ? 'right' : 'left';
}

/** Keyboard: the key that moves to the NEXT datum in data order, given how the axis runs on screen. */
export function nextKey(direction: Direction): 'ArrowRight' | 'ArrowLeft' {
  return direction === 'rtl' ? 'ArrowLeft' : 'ArrowRight';
}

/** An arrow cue is shown when a time axis runs against the reading direction. */
export function needsDirectionCue(semantics: HorizontalSemantics, uiDirection: Direction, axis: Direction): boolean {
  return semantics === 'time' && axis !== uiDirection;
}
