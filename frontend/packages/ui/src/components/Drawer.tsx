import * as RadixDialog from '@radix-ui/react-dialog';
import { useI18n } from '@northstar/i18n';
import type { ReactNode } from 'react';

import { Icon } from './icons';
import { useReturnFocus } from './returnFocus';

/**
 * Panel sliding in from the logical start (the sidebar on small screens, DESIGN_SYSTEM §4), or from the end for a
 * side panel such as the AI assistant (S-14: 420 px, the whole screen on mobile).
 */
export function Drawer({
  open,
  onOpenChange,
  title,
  children,
  side = 'start',
  header,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children: ReactNode;
  side?: 'start' | 'end';
  header?: ReactNode; // shown under the title
}) {
  const { t } = useI18n();
  useReturnFocus(open);
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-overlay" />
        <RadixDialog.Content
          aria-describedby={undefined}
          className={
            side === 'start'
              ? 'fixed inset-y-0 start-0 z-50 flex w-72 max-w-[85vw] flex-col gap-4 border-e border-line bg-raised p-4 text-ink shadow-3'
              : 'fixed inset-y-0 end-0 z-50 flex w-full flex-col gap-4 border-s border-line bg-raised p-4 text-ink shadow-3 sm:w-[420px]'
          }
        >
          <div className="flex items-center justify-between gap-2">
            <RadixDialog.Title className="text-heading-sm font-semibold">{title}</RadixDialog.Title>
            <RadixDialog.Close
              className="rounded-md p-1 text-ink-secondary hover:bg-hover"
              aria-label={t('common.close')}
            >
              <Icon name="close" size={20} />
            </RadixDialog.Close>
          </div>
          {header}
          {children}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
