/** Shared pieces of the billing screens (S1.7a): statuses, what stops a draft, and PDF links. */
import type { Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Icon, StatusBadge, type Tone } from '@northstar/ui';
import { Link } from '@tanstack/react-router';

export type InvoiceRow = Schemas['InvoiceRowOut'];
export type Invoice = Schemas['InvoiceOut'];
export type Payment = Schemas['PaymentOut'];

type State = InvoiceRow['status'] | 'late' | 'partly' | 'paid' | 'credited';
const TONES: Record<State, Tone> = {
  draft: 'neutral',
  issued: 'info',
  late: 'danger',
  partly: 'info',
  paid: 'success',
  credited: 'neutral',
  void: 'neutral',
};

/** An issued invoice shows where its payment stands. */
function stateOf(i: InvoiceRow): State {
  if (i.status !== 'issued') return i.status;
  if (i.owed_minor === 0) return i.paid_minor > 0 || i.total_minor === 0 ? 'paid' : 'credited';
  if (i.days_late > 0) return 'late';
  return i.paid_minor > 0 ? 'partly' : 'issued';
}

export const ready = (i: InvoiceRow) => i.status === 'draft' && i.issues.length === 0 && !i.needs_second_person;

export function useClientName() {
  const { locale } = useI18n();
  return (i: { company_name_en: string; company_name_ar: string }) =>
    locale === 'ar' ? i.company_name_ar || i.company_name_en : i.company_name_en || i.company_name_ar;
}

export function InvoiceStatus({ invoice }: { invoice: InvoiceRow }) {
  const { t } = useI18n();
  const state = stateOf(invoice);
  return (
    <span className="inline-flex flex-wrap gap-1">
      <StatusBadge tone={TONES[state]} label={t(`billing.status.${state}`)} />
      {invoice.einvoice === 'rejected' ? <StatusBadge tone="danger" label={t('einvoice.rejected')} /> : null}
      {invoice.einvoice === 'waiting' ? <StatusBadge tone="warning" label={t('einvoice.unregistered')} /> : null}
    </span>
  );
}

/** Invoices and payments share one menu entry. */
export function BillingNav() {
  const { t } = useI18n();
  const { can } = useAuth();
  if (!can('finance.payments:read') || !can('finance.invoices:read')) return null;
  return (
    <nav aria-label={t('billing.views')} className="mb-6 flex gap-2">
      {(
        [
          ['/invoices', 'billing.title'],
          ['/payments', 'billing.payments'],
        ] as const
      ).map(([to, label]) => (
        <Link
          key={to}
          to={to}
          className="rounded-md px-3 py-1.5 aria-[current=page]:bg-brand-subtle aria-[current=page]:font-medium"
        >
          {t(label)}
        </Link>
      ))}
    </nav>
  );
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
