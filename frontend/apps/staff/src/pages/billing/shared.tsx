/** Shared pieces of the billing screens (S1.7a): statuses, what stops a draft, and PDF links. */
import type { Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Icon, StatusBadge, type Tone } from '@northstar/ui';

export type InvoiceRow = Schemas['InvoiceRowOut'];
export type Invoice = Schemas['InvoiceOut'];

const TONES: Record<InvoiceRow['status'], Tone> = { draft: 'neutral', issued: 'success', void: 'neutral' };

export const ready = (i: InvoiceRow) => i.status === 'draft' && i.issues.length === 0 && !i.needs_second_person;

export function useClientName() {
  const { locale } = useI18n();
  return (i: { company_name_en: string; company_name_ar: string }) =>
    locale === 'ar' ? i.company_name_ar || i.company_name_en : i.company_name_en || i.company_name_ar;
}

export function InvoiceStatus({ invoice }: { invoice: InvoiceRow }) {
  const { t } = useI18n();
  return <StatusBadge tone={TONES[invoice.status]} label={t(`billing.status.${invoice.status}`)} />;
}

/** Why a draft cannot be issued yet, in words. */
export function Issues({ invoice }: { invoice: InvoiceRow }) {
  const { t } = useI18n();
  const texts = [
    ...invoice.issues.map((code) => t(`billing.issue.${code}` as MessageKey)),
    ...(invoice.needs_second_person ? [t('billing.issue.second_person')] : []),
  ];
  return texts.length === 0 ? null : (
    <ul className="flex flex-col gap-1 text-sm text-warning">
      {texts.map((text) => (
        <li key={text} className="flex items-start gap-1">
          <Icon name="alert" size={16} className="mt-0.5 shrink-0" />
          <span>{text}</span>
        </li>
      ))}
    </ul>
  );
}

export function PdfLink({ id, lang }: { id: string; lang: 'en' | 'ar' }) {
  const { t } = useI18n();
  return (
    <Button asChild>
      <a href={`/api/v1/invoices/${id}/pdf?lang=${lang}`} target="_blank" rel="noopener">
        <Icon name="download" />
        {t(lang === 'ar' ? 'billing.pdfArabic' : 'billing.pdfEnglish')}
      </a>
    </Button>
  );
}

/** Amounts in several currencies are never added together. */
export function totalsByCurrency(invoices: InvoiceRow[]): [string, number][] {
  const totals = new Map<string, number>();
  for (const i of invoices) totals.set(i.currency, (totals.get(i.currency) ?? 0) + i.total_minor);
  return [...totals];
}
