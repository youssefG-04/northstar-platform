import * as Dropdown from '@radix-ui/react-dropdown-menu';
import { useI18n } from '@northstar/i18n';
import type { ReactNode } from 'react';

export interface MenuItem {
  key: string;
  label: ReactNode;
  onSelect: () => void;
  checked?: boolean;
}

/**
 * Dropdown menu on Radix (roving focus, typeahead, Escape), aligned to the logical end in RTL. The trigger keeps its
 * own accessible name (its visible text, or an aria-label for icon-only triggers: WCAG 2.5.3); `label` names the menu.
 */
export function Menu({ trigger, label, items }: { trigger: ReactNode; label: string; items: MenuItem[] }) {
  const { dir } = useI18n();
  return (
    <Dropdown.Root dir={dir}>
      <Dropdown.Trigger asChild>{trigger}</Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content
          align="end"
          sideOffset={6}
          aria-label={label}
          className="z-50 min-w-48 rounded-md border border-line bg-surface p-1 text-ink shadow-2"
        >
          {items.map((item) => (
            <Dropdown.Item
              key={item.key}
              onSelect={item.onSelect}
              className="flex h-9 cursor-pointer items-center gap-2 rounded-sm px-3 text-md outline-none data-[highlighted]:bg-subtle"
              {...(item.checked !== undefined ? { 'aria-checked': item.checked, role: 'menuitemradio' } : {})}
            >
              {item.label}
            </Dropdown.Item>
          ))}
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}
