/** An invoice run (S-51): what could not be billed first, then the drafts by client, then issuing them together. */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, EmptyState, ErrorState, formatDuration, Icon, LoadingState } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link } from '@tanstack/react-router';
import { useState } from 'react';

import { problemMessage } from '../../app/forms';
import { today } from '../time/task';
import { InvoiceStatus, Issues, ready, totalsByCurrency, useClientName, type InvoiceRow } from './shared';

type Run = Schemas['RunOut'];
const route = getRouteApi('/app/invoice-runs/$runId');

function Exceptions({ run }: { run: Run }) {
  const { t, locale, money } = useI18n();
  const { can } = useAuth();
  const clientName = useClientName();
  if (run.exceptions.length === 0) return null;
  return (
    <section aria-labelledby="exceptions-heading" className="mb-6">
      <h2 id="exceptions-heading" className="mb-2 text-heading-sm font-semibold">
        {t('billing.exceptions')}
      </h2>
      <ul className="flex flex-col divide-y divide-line rounded-md border border-line px-4">
        {run.exceptions.map((e, i) => (
          <li key={i} className="flex flex-wrap items-start justify-between gap-2 py-3">
            <span className="flex flex-col gap-1">
              <Link to="/agreements/$agreementId" params={{ agreementId: e.agreement_id }} className="text-brand-text">
                <bdi>{clientName(e)}</bdi> · <bdi className="ns-code">{e.agreement_number}</bdi>
              </Link>
              <span>
                {t(`billing.exception.${e.code}` as MessageKey, {
                  time: formatDuration(e.minutes, locale),
                  currency: e.currency,
                  amount: money(e.amount_minor, e.currency || 'EGP'),
                })}
              </span>
            </span>
            {e.code === 'unapproved_time' ? (
              <Link to="/time" search={{ view: 'team' }} className="text-brand-text">
                {t('billing.openTime')}
              </Link>
            ) : null}
            {e.code === 'unapproved_expense' && can('finance.expenses:read') ? (
              <Link to="/expenses" className="text-brand-text">
                {t('billing.openExpenses')}
              </Link>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

function IssueDialog({ invoices, onClose }: { invoices: InvoiceRow[]; onClose: () => void }) {
  const { t, money, number } = useI18n();
  const clientName = useClientName();
  const queryClient = useQueryClient();
  const [done, setDone] = useState<number | null>(null);
  const [failures, setFailures] = useState<string[]>([]);
  const issue = async () => {
    const failed: string[] = [];
    setDone(0);
    for (const [index, i] of invoices.entries()) {
      try {
        // One key per draft version: repeating the batch never issues an invoice twice.
        await api.POST('/api/v1/invoices/{invoice_id}/issue', {
          params: {
            path: { invoice_id: i.id },
            header: { 'If-Match': `"${i.version}"`, 'Idempotency-Key': `issue-${i.id}-${i.version}` },
          },
          body: { today: today() },
        });
      } catch (error) {
        failed.push(`${clientName(i)}: ${problemMessage(error, t('state.error.title'))}`);
      }
      setDone(index + 1);
    }
    await queryClient.invalidateQueries();
    setFailures(failed);
    if (failed.length === 0) onClose();
  };
  const running = done !== null && done < invoices.length;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && !running && onClose()}
      title={t('billing.issueMany', { count: invoices.length })}
      description={t('billing.issueHelp')}
    >
      <dl className="mb-4 flex flex-col gap-1">
        {totalsByCurrency(invoices).map(([currency, total]) => (
          <div key={currency} className="flex justify-between gap-4">
            <dt>{t('billing.totalIn', { currency })}</dt>
            <dd className="ns-tabular font-medium">{money(total, currency)}</dd>
          </div>
        ))}
      </dl>
      {done !== null ? (
        <p role="status" className="mb-4">
          {t('billing.issuing', { done: number(done), count: number(invoices.length) })}
        </p>
      ) : null}
      {failures.length ? (
        <ul role="alert" className="mb-4 text-danger">
          {failures.map((f) => (
            <li key={f}>{f}</li>
          ))}
        </ul>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button onClick={onClose} disabled={running}>
          {t(done === null ? 'common.cancel' : 'common.close')}
        </Button>
        {done === null ? (
          <Button variant="primary" onClick={() => void issue()}>
            {t('billing.issueNow')}
          </Button>
        ) : null}
      </div>
    </Dialog>
  );
}

export function InvoiceRunPage() {
  const { t, money, date } = useI18n();
  const { can } = useAuth();
  const clientName = useClientName();
  const { runId } = route.useParams();
  const [batch, setBatch] = useState<InvoiceRow[] | null>(null);
  const query = $api.useQuery('get', '/api/v1/invoice-runs/{run_id}', { params: { path: { run_id: runId } } });
  if (query.isPending) return <LoadingState />;
  if (query.isError)
    return (
      <ErrorState message={problemMessage(query.error, t('state.error.title'))} onRetry={() => void query.refetch()} />
    );
  const run = query.data;
  const issuable = run.proposals.filter(ready);
  return (
    <>
      <Link to="/invoices" className="mb-2 inline-flex items-center gap-1 text-brand-text">
        <Icon name="back" size={16} />
        {t('billing.title')}
      </Link>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('billing.run.title', { date: date(run.through) })}</h1>
        {can('finance.invoices:issue') && issuable.length ? (
          <Button variant="primary" onClick={() => setBatch(issuable)}>
            <Icon name="check" />
            {t('billing.issueMany', { count: issuable.length })}
          </Button>
        ) : null}
      </div>
      <Exceptions run={run} />
      <section aria-labelledby="drafts-heading">
        <h2 id="drafts-heading" className="mb-2 text-heading-sm font-semibold">
          {t('billing.run.invoices')}
        </h2>
        {run.proposals.length === 0 ? (
          <EmptyState title={t('billing.run.nothing')} body={t('billing.run.nothingHelp')} />
        ) : (
          <ul className="flex flex-col divide-y divide-line rounded-md border border-line px-4">
            {run.proposals.map((i) => (
              <li key={i.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
                <span className="flex flex-col gap-1">
                  <Link to="/invoices/$invoiceId" params={{ invoiceId: i.id }} className="font-medium text-brand-text">
                    <bdi>{clientName(i)}</bdi> · <bdi className="ns-code">{i.number || i.agreement_number}</bdi>
                  </Link>
                  <bdi className="text-sm text-ink-muted">{i.agreement_name}</bdi>
                  <Issues invoice={i} />
                </span>
                <span className="flex items-center gap-3">
                  <InvoiceStatus invoice={i} />
                  <span className="ns-tabular font-medium">{money(i.total_minor, i.currency)}</span>
                </span>
              </li>
            ))}
          </ul>
        )}
      </section>
      {batch ? <IssueDialog invoices={batch} onClose={() => setBatch(null)} /> : null}
    </>
  );
}
