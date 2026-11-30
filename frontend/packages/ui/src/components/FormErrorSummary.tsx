import { useI18n } from '@northstar/i18n';
import { useEffect, useRef } from 'react';

export interface SummaryItem {
  fieldId: string;
  message: string;
}

/** Shown on submit when there are errors; takes focus and links to each field (DESIGN_SYSTEM §11). */
export function FormErrorSummary({ items }: { items: SummaryItem[] }) {
  const { t } = useI18n();
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (items.length) ref.current?.focus();
  }, [items]);
  if (!items.length) return null;
  return (
    <div
      ref={ref}
      tabIndex={-1}
      role="alert"
      className="rounded-md border border-danger-border bg-danger-bg p-4 text-danger"
    >
      <p className="font-semibold">{t('form.errorSummary', { count: items.length })}</p>
      <ul className="mt-2 list-disc ps-5">
        {items.map((item) => (
          <li key={item.fieldId}>
            <a href={`#${item.fieldId}`} className="underline">
              {item.message}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
