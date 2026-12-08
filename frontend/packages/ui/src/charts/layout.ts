/** Chart layout helpers: margins sized to the actual labels, so nothing is clipped in either direction. */
const CHAR = 7.2; // average advance at 12px in Noto Sans / Noto Sans Arabic

export function textWidth(text: string): number {
  return Math.ceil(text.length * CHAR);
}

export interface Margins {
  top: number;
  bottom: number;
  left: number;
  right: number;
}

/** The value axis sits on `valueSide`; direct end-labels (if any) sit at the end of the horizontal axis. */
export function margins(
  valueSide: 'left' | 'right',
  tickLabels: string[],
  endLabels: string[],
  endSide: 'left' | 'right',
): Margins {
  const axis = Math.max(32, ...tickLabels.map(textWidth)) + 12;
  const end = endLabels.length ? Math.max(...endLabels.map(textWidth)) + 16 : 16;
  return {
    top: 12,
    bottom: 32,
    left: valueSide === 'left' ? axis : endSide === 'left' ? end : 16,
    right: valueSide === 'right' ? axis : endSide === 'right' ? end : 16,
  };
}

/**
 * SVG text-anchor is relative to the text's inline direction, which an Arabic page makes RTL ("start" = right).
 * Charts think visually (labels extend left of the value axis, or right of a line's end), so map intent to anchor.
 */
export function anchorFor(extend: 'left' | 'right', uiDirection: 'ltr' | 'rtl'): 'start' | 'end' {
  const leftwards = uiDirection === 'rtl' ? 'start' : 'end';
  const rightwards = uiDirection === 'rtl' ? 'end' : 'start';
  return extend === 'left' ? leftwards : rightwards;
}

export const LINE_HEIGHT = 14;

/** A category label broken into lines no wider than `width` (whole words; a word longer than that keeps a line). */
export function wrapLabel(text: string, width: number): string[] {
  const lines: string[] = [];
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const last = lines.at(-1);
    if (last !== undefined && textWidth(`${last} ${word}`) <= width) lines[lines.length - 1] = `${last} ${word}`;
    else lines.push(word);
  }
  return lines.length ? lines : [''];
}
