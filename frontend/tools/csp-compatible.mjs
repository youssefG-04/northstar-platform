// Libraries made to run under the content security policy (ST-WEB-01; tools/security-headers.mjs). A Vite plugin for
// both apps, in development, builds and unit tests alike:
// - react-style-singleton (Radix dialogs' scroll lock) adopts a constructed stylesheet instead of an inline <style>.
// Zod's check for `new Function` is turned off in the apps' entry points (`z.config({ jitless: true })`).
import { fileURLToPath } from 'node:url';

const STYLE_SINGLETON = fileURLToPath(new URL('../packages/ui/src/csp/style-singleton.ts', import.meta.url));

/** @returns {import('vite').Plugin} */
export function cspCompatible() {
  return {
    name: 'northstar-csp-compatible',
    config: () => ({ resolve: { alias: { 'react-style-singleton': STYLE_SINGLETON } } }),
  };
}
