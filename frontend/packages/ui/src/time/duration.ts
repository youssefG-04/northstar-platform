/**
 * Durations for time entry (FRONTEND_COMPONENT_SPECIFICATION §2.10, DurationField). People type time the way they
 * say it: "1:30", "1.5" or "1,5" (hours), "2h", "45m", "2h 30m", in Western or Arabic-Indic digits. A bare number
 * is hours. The result is whole minutes, or null when the text is not a duration (empty text is 0).
 */
const ARABIC_DIGITS = /[٠-٩۰-۹]/g;
const MAX_MINUTES = 24 * 60;

function westernDigits(text: string): string {
  return text.replace(ARABIC_DIGITS, (d) => String((d.codePointAt(0) ?? 0) & 0xf));
}

/** `max`: the most minutes allowed (a day, unless the duration covers a longer period). */
export function parseDuration(input: string, max = MAX_MINUTES): number | null {
  const text = westernDigits(input)
    .trim()
    .toLowerCase()
    .replace(/[٫,]/g, '.') // Arabic decimal separator and comma
    .replace(/٬/g, '') // Arabic thousands separator
    .replace(/\s+/g, ' ');
  if (text === '') return 0;
  let minutes: number | null = null;
  const clock = /^(\d{1,3}):([0-5]\d)$/.exec(text);
  const units = /^(?:(\d+(?:\.\d+)?)\s*(?:h|hr|hrs|س|ساعة|ساعات))?\s*(?:(\d+)\s*(?:m|min|mins|د|دقيقة|دقائق))?$/.exec(
    text,
  );
  if (clock) {
    minutes = Number(clock[1]) * 60 + Number(clock[2]);
  } else if (/^\d+(?:\.\d+)?$/.test(text)) {
    minutes = Math.round(Number(text) * 60);
  } else if (units && (units[1] || units[2])) {
    minutes = Math.round(Number(units[1] ?? 0) * 60) + Number(units[2] ?? 0);
  }
  if (minutes === null || !Number.isFinite(minutes) || minutes < 0 || minutes > max) return null;
  return minutes;
}

/** "1:05" in the reader's digits; empty for zero when `blankZero`. */
export function formatDuration(minutes: number, locale: string, blankZero = false): string {
  if (blankZero && minutes === 0) return '';
  const numbering = locale === 'ar' ? 'ar-EG' : 'en-GB';
  const hours = new Intl.NumberFormat(numbering, { useGrouping: false }).format(Math.floor(minutes / 60));
  const rest = new Intl.NumberFormat(numbering, { minimumIntegerDigits: 2 }).format(minutes % 60);
  return `${hours}:${rest}`;
}
