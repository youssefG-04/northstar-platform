/**
 * `react-style-singleton` without a `<style>` element (ST-WEB-01). Radix dialogs lock the page's scroll through
 * react-remove-scroll, which adds its rules with this package; the original writes them into an inline `<style>`
 * element, which the content security policy refuses (`style-src 'self'`, no `unsafe-inline`). This one adopts a
 * constructed stylesheet instead, which the policy does not govern. Same API, same counting: the rules are added
 * when the first user mounts and removed when the last one unmounts. Every build resolves the package here
 * (tools/csp-compatible.mjs).
 */
import { useEffect } from 'react';

type Sheet = { add: (style: string) => void; remove: () => void };

function adopt(css: string): () => void {
  if (typeof document === 'undefined') return () => undefined;
  if (!('adoptedStyleSheets' in document) || typeof CSSStyleSheet === 'undefined') return () => undefined;
  const sheet = new CSSStyleSheet();
  sheet.replaceSync(css);
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
  return () => {
    document.adoptedStyleSheets = document.adoptedStyleSheets.filter((s) => s !== sheet);
  };
}

export function stylesheetSingleton(): Sheet {
  let counter = 0;
  let drop: (() => void) | null = null;
  return {
    add(style: string) {
      if (counter === 0) drop = adopt(style);
      counter++;
    },
    remove() {
      counter--;
      if (counter === 0 && drop) {
        drop();
        drop = null;
      }
    },
  };
}

export function styleHookSingleton(): (styles: string, isDynamic?: boolean) => void {
  const sheet = stylesheetSingleton();
  return function useStyle(styles: string, isDynamic?: boolean) {
    // as the original: the rules are taken once, unless they are marked dynamic
    const key = Boolean(styles) && isDynamic;
    useEffect(() => {
      sheet.add(styles);
      return () => sheet.remove();
      // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [key]);
  };
}

export function styleSingleton(): (props: { styles: string; dynamic?: boolean }) => null {
  const useStyle = styleHookSingleton();
  return function Sheet({ styles, dynamic }: { styles: string; dynamic?: boolean }) {
    useStyle(styles, dynamic);
    return null;
  };
}
