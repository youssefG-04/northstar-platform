import * as RadixDialog from '@radix-ui/react-dialog';
import { useI18n } from '@northstar/i18n';
import type { ReactNode } from 'react';

import { Icon } from './icons';
import { useReturnFocus } from './returnFocus';

/** Modal dialog on Radix (focus trap, Escape, aria). The close button sits at the logical end. */
export function Dialog({
  open,
  onOpenChange,
  title,
  description,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children: ReactNode;
}) {
  const { t } = useI18n();
  useReturnFocus(open);
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      <RadixDialog.Portal>
        <RadixDialog.Overlay className="fixed inset-0 bg-overlay" />
        <RadixDialog.Content
          className="fixed inset-0 m-auto h-fit max-h-[90vh] w-[min(32rem,calc(100vw-2rem))] overflow-y-auto rounded-lg border border-line bg-raised p-6 text-ink shadow-3"
          {...(description ? {} : { 'aria-describedby': undefined })}
        >
          <div className="mb-4 flex items-start justify-between gap-4">
            <RadixDialog.Title className="text-heading-md font-semibold">{title}</RadixDialog.Title>
            <RadixDialog.Close
              className="rounded-md p-1 text-ink-secondary hover:bg-hover"
              aria-label={t('common.close')}
            >
              <Icon name="close" size={20} />
            </RadixDialog.Close>
          </div>
          {description ? (
            <RadixDialog.Description className="mb-4 text-ink-secondary">{description}</RadixDialog.Description>
          ) : null}
          {children}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}
