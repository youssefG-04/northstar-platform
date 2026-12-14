/**
 * Checks of a pair of catalogues, English and Arabic (ACCEPTANCE_CRITERIA §3, Localization; S1.13 part 5b). Used by
 * the shared catalogue's tests and by the portal's. Each returns the problems found, as "key: what is wrong".
 */
type Catalog = Record<string, string>;

const PLURAL_KINDS = new Set(['plural', 'selectordinal']);
/** The categories Arabic distinguishes (CLDR): a plural in Arabic gives each its own words. */
export const ARABIC_PLURAL = ['zero', 'one', 'two', 'few', 'many', 'other'] as const;
const ARABIC_LETTER = /[؀-ۿ]/;

interface Argument {
  name: string;
  kind: string;
  branches: string[];
}

/** The arguments of an ICU message, at every depth, with the branch selectors of plurals and selects. */
export function argumentsOf(message: string): Argument[] {
  const found: Argument[] = [];
  let i = 0;
  const readUntil = (stops: string): string => {
    const start = i;
    while (i < message.length && !stops.includes(message.charAt(i))) i += 1;
    return message.slice(start, i).trim();
  };
  const text = (): void => {
    // literal text (and `#`) up to an argument or the end of the branch
    while (i < message.length && message[i] !== '{' && message[i] !== '}') i += 1;
  };
  const argument = (): void => {
    i += 1; // {
    const name = readUntil(',}');
    if (message[i] === '}') {
      i += 1;
      found.push({ name, kind: 'simple', branches: [] });
      return;
    }
    i += 1; // ,
    const kind = readUntil(',}');
    const entry: Argument = { name, kind, branches: [] };
    found.push(entry);
    if (message[i] === '}') {
      i += 1;
      return;
    }
    i += 1; // ,
    if (!PLURAL_KINDS.has(kind) && kind !== 'select') {
      readUntil('}'); // a number or date style
      i += 1;
      return;
    }
    for (;;) {
      const selector = readUntil('{}');
      if (message[i] === '}') {
        i += 1;
        return;
      }
      if (selector && !selector.startsWith('offset:')) entry.branches.push(selector.split(/\s+/).pop() ?? selector);
      i += 1; // {
      branch();
      i += 1; // }
    }
  };
  const branch = (): void => {
    for (;;) {
      text();
      if (i >= message.length || message[i] === '}') return;
      argument();
    }
  };
  branch();
  return found;
}

const names = (message: string): string[] => [...new Set(argumentsOf(message).map((a) => a.name))].sort();

/** Every key in both, with the same arguments. */
export function sameArguments(en: Catalog, ar: Catalog): string[] {
  const problems = Object.keys(en)
    .filter((k) => !(k in ar))
    .map((k) => `${k}: no Arabic`);
  problems.push(
    ...Object.keys(ar)
      .filter((k) => !(k in en))
      .map((k) => `${k}: no English`),
  );
  for (const key of Object.keys(en).filter((k) => k in ar)) {
    const [e, a] = [names(en[key] ?? ''), names(ar[key] ?? '')];
    if (e.join() !== a.join()) problems.push(`${key}: arguments ${e.join(', ')} in English, ${a.join(', ')} in Arabic`);
  }
  return problems;
}

/** Arabic plurals give every Arabic category its words (an exact `=0` counts for zero). */
export function completePlurals(ar: Catalog): string[] {
  const problems: string[] = [];
  for (const [key, message] of Object.entries(ar)) {
    for (const arg of argumentsOf(message).filter((a) => a.kind === 'plural')) {
      const has = new Set(arg.branches.map((b) => (b === '=0' ? 'zero' : b)));
      const missing = ARABIC_PLURAL.filter((c) => !has.has(c));
      if (missing.length) problems.push(`${key}: no ${missing.join(', ')}`);
    }
  }
  return problems;
}

/** Arabic text is written in Arabic, but for what is meant to stay as it is (`allowed`). */
export function writtenInArabic(ar: Catalog, allowed: readonly string[]): string[] {
  return Object.entries(ar)
    .filter(([key, message]) => !allowed.includes(key) && !ARABIC_LETTER.test(message))
    .map(([key, message]) => `${key}: "${message}" has no Arabic`);
}

/** Arabic punctuation after Arabic words: the Arabic comma, semicolon and question mark. */
export function arabicPunctuation(ar: Catalog): string[] {
  return Object.entries(ar)
    .filter(([, message]) => /[؀-ۿ]\s*[,;?]/.test(message))
    .map(([key]) => `${key}: a Latin comma, semicolon or question mark after Arabic`);
}
