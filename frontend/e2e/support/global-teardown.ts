/** Fails the run when the browser reported a content security policy violation (support/csp.ts). */
import { violations } from './csp';

export default function globalTeardown(): void {
  const found = violations();
  if (found.length) {
    throw new Error(`${found.length} content security policy violations:\n${found.slice(0, 20).join('\n')}`);
  }
}
