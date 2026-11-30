import * as RadixDialog from '@radix-ui/react-dialog';
import { useI18n } from '@northstar/i18n';
import type { ReactNode } from 'react';

import { Icon } from './icons';

/** Panel sliding in from the logical start (the sidebar on small screens, DESIGN_SYSTEM §4). */
export function Drawer({
  open,
  onOpenChange,
  title,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children: ReactNode;
}) {
  const { t } = useI18n();
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 z-40 bg-ink/40" />
        <RadixDialog.Content
          aria-describedby={undefined}
          className="fixed inset-y-0 start-0 z-50 flex w-72 max-w-[85vw] flex-col gap-4 border-e border-line bg-surface p-4 text-ink shadow-3"
        >
          <div className="flex items-center justify-between">
            <RadixDialog.Title className="text-heading-sm font-semibold">{title}</RadixDialog.Title>
            <RadixDialog.Close
              className="rounded-md p-1 text-ink-secondary hover:bg-subtle"
              aria-label={t('common.close')}
            >
              <Icon name="close" size={20} />
            </RadixDialog.Close>
          </div>
          {children}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
