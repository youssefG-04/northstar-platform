/** FR-POR-03: the invoices sent to the client, what is still owed, and the statement. */
import { $api, type Schemas } from '@northstar/api-client';
import { EmptyState, ErrorState, Icon, LoadingState, StatusBadge, type Tone } from '@northstar/ui';

import { useT, type PortalKey } from '../i18n';

type Invoice = Schemas['PortalInvoice'];
const TONES: Record<Invoice['status'], Tone> = { paid: 'success', due: 'info', overdue: 'danger' };

function InvoiceCard({ invoice }: { invoice: Invoice }) {
  const { t, money, date, locale } = useT();
  const seller =
    locale === 'ar'
      ? invoice.seller_name_ar || invoice.seller_name_en
      : invoice.seller_name_en || invoice.seller_name_ar;
  return (
    <li className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-semibold text-ink">
          <bdi>{invoice.number}</bdi>
        </span>
        <StatusBadge tone={TONES[invoice.status]} label={t(`invoice.status.${invoice.status}` as PortalKey)} />
      </div>
      <p className="text-sm text-ink-secondary">
        <bdi>{seller}</bdi> · {t('invoice.issued', { date: date(invoice.issue_date) })} ·{' '}
        {t('invoice.due', { date: date(invoice.due_date) })}
      </p>
      <dl className="grid grid-cols-2 gap-2 text-sm">
        <div>
          <dt className="text-ink-muted">{t('invoice.total')}</dt>
          <dd className="ns-tabular">{money(invoice.total_minor, invoice.currency)}</dd>
        </div>
        <div>
          <dt className="text-ink-muted">{t('invoice.owed')}</dt>
          <dd className="ns-tabular font-semibold">{money(invoice.owed_minor, invoice.currency)}</dd>
        </div>
      </dl>
      <a
        href={`/api/v1/portal/invoices/${invoice.id}/pdf?lang=${locale}`}
        className="inline-flex items-center gap-2 text-brand-text underline"
      >
        <Icon name="download" /> {t('invoice.pdf', { number: invoice.number })}
      </a>
    </li>
  );
}

function Statements() {
  const { t, money, date } = useT();
  const query = $api.useQuery('get', '/api/v1/portal/statements');
  if (!query.data?.length) return null;
  return (
    <section aria-labelledby="statement" className="flex flex-col gap-3">
      <h2 id="statement" className="text-heading-sm font-semibold text-ink">
        {t('statement.title')}
      </h2>
      {query.data.map((s) => (
        <div key={s.currency} className="overflow-x-auto rounded-lg border border-line bg-surface">
          <table className="w-full text-sm">
            <caption className="p-3 text-start text-ink-secondary">
              {t('statement.balance', { amount: money(s.owed_minor, s.currency) })}
            </caption>
            <thead>
              <tr className="border-y border-line text-ink-muted">
                <th scope="col" className="p-2 text-start font-normal">
                  {t('statement.date')}
                </th>
                <th scope="col" className="p-2 text-start font-normal">
                  {t('statement.entry')}
                </th>
                <th scope="col" className="p-2 text-end font-normal">
                  {t('statement.amount')}
                </th>
                <th scope="col" className="p-2 text-end font-normal">
                  {t('statement.running')}
                </th>
              </tr>
            </thead>
            <tbody>
              {s.lines.map((line, i) => (
                <tr key={i} className="border-b border-line last:border-0">
                  <td className="p-2 whitespace-nowrap">{date(line.on)}</td>
                  <td className="p-2">
                    {t(`statement.kind.${line.kind}` as PortalKey)} <bdi>{line.reference}</bdi>
                  </td>
                  <td className="p-2 text-end ns-tabular">{money(line.amount_minor, s.currency)}</td>
                  <td className="p-2 text-end ns-tabular">{money(line.balance_minor, s.currency)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

export function InvoicesPage() {
  const { t } = useT();
  const query = $api.useQuery('get', '/api/v1/portal/invoices');
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-heading-md font-semibold text-ink">{t('nav.invoices')}</h1>
      {query.isPending ? (
        <LoadingState />
      ) : query.isError ? (
        <ErrorState message={t('error.title')} onRetry={() => void query.refetch()} />
      ) : query.data.length ? (
        <ul className="flex flex-col gap-3">
          {query.data.map((invoice) => (
            <InvoiceCard key={invoice.id} invoice={invoice} />
          ))}
        </ul>
      ) : (
        <EmptyState title={t('invoice.none')} body={t('invoice.noneBody')} />
      )}
      <Statements />
    </div>
  );
}
