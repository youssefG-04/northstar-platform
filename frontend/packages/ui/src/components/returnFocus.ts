import { useEffect } from 'react';

/**
 * When a dialog or a drawer closes, the focus goes back to what had it when it opened (WCAG 2.4.3; S1.13 part 5b).
 * Radix does this when it closes the dialog itself; this also covers a dialog its page removes as it closes (rendered
 * only while open), whose focus would otherwise be lost to the page's body.
 */
export function useReturnFocus(open: boolean): void {
  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    return () => {
      // after Radix's own return, and only if the focus was lost
      window.setTimeout(() => {
        const lost = !document.activeElement || document.activeElement === document.body;
        if (lost && opener?.isConnected) opener.focus();
      }, 0);
    };
  }, [open]);
}
