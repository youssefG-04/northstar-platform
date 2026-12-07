/** Invoices (S-50): what was drafted and issued, and starting an invoice run (S-51, step 1). */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, DataGrid, Dialog, Icon, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link, useNavigate } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { today } from '../time/task';
import { BillingNav, InvoiceStatus, Issues, useClientName } from './shared';

const STATUSES = ['draft', 'issued', 'unpaid', 'late', 'paid', 'void'] as const;
type Status = '' | (typeof STATUSES)[number];
const KINDS = ['fixed', 'tm', 'retainer'] as const;

/** The last day of this month: what a month-end run bills. */
function monthEnd(): string {
  const [year, month] = today().split('-').map(Number) as [number, number];
  return new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10);
}

function RunDialog({ onClose }: { onClose: () => void }) {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const entities = $api.useQuery('get', '/api/v1/finance/legal-entities');
  const options = (entities.data ?? []).filter((e) => !e.archived);
  const [form, setForm] = useState({ entity: '', through: monthEnd(), kind: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const entity = form.entity || options[0]?.id;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.POST('/api/v1/invoice-runs', {
        body: {
          ...(entity ? { legal_entity_id: entity } : {}),
          through: form.through,
          kinds: KINDS.filter((k) => k === form.kind),
        },
      });
      await queryClient.invalidateQueries();
      if (data) await navigate({ to: '/invoice-runs/$runId', params: { runId: data.id } });
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('billing.run.new')}
      description={t('billing.run.help')}
    >
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <SelectField
          id="run-entity"
          label={t('billing.entity')}
          value={entity ?? ''}
          error={errors.legal_entity_id}
          options={options.map((e) => ({
            value: e.id,
            label: locale === 'ar' ? e.name_ar || e.name_en : e.name_en || e.name_ar,
          }))}
          onChange={(e) => setForm({ ...form, entity: e.target.value })}
        />
        <TextField
          id="run-through"
          type="date"
          label={t('billing.run.through')}
          hint={t('billing.run.throughHint')}
          required
          value={form.through}
          error={errors.through}
          onChange={(e) => setForm({ ...form, through: e.target.value })}
        />
        <SelectField
          id="run-kind"
          label={t('agreements.kind')}
          value={form.kind}
          options={[
            { value: '', label: t('billing.run.allKinds') },
            ...KINDS.map((k) => ({ value: k, label: t(`agreements.kind.${k}`) })),
          ]}
          onChange={(e) => setForm({ ...form, kind: e.target.value })}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary" disabled={busy || !entity || !form.through}>
            {t('billing.run.start')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function InvoiceDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const query = $api.useQuery('get', '/api/v1/agreements', { params: { query: {} } });
  const agreements = (query.data ?? []).filter((a) => !['draft', 'submitted'].includes(a.status));
  const [chosen, setChosen] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      const { data } = await api.POST('/api/v1/invoices', { body: { agreement_id: chosen } });
      await queryClient.invalidateQueries();
      if (data) await navigate({ to: '/invoices/$invoiceId', params: { invoiceId: data.id } });
    } catch (error) {
      setFailure(fieldErrors(error, t).agreement_id ?? problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('billing.new')}
      description={t('billing.newHelp')}
    >
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <SelectField
          id="invoice-agreement"
          label={t('billing.agreement')}
          value={chosen}
          options={[
            { value: '', label: t('billing.chooseAgreement') },
            ...agreements.map((a) => ({ value: a.id, label: `${a.number}: ${a.name}` })),
          ]}
          onChange={(e) => setChosen(e.target.value)}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary" disabled={!chosen}>
            {t('billing.create')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Runs() {
  const { t, date, number } = useI18n();
  const query = $api.useQuery('get', '/api/v1/invoice-runs');
  const runs = (query.data ?? []).slice(0, 5);
  if (runs.length === 0) return null;
  return (
    <section aria-labelledby="runs-heading" className="mb-6">
      <h2 id="runs-heading" className="mb-2 text-heading-sm font-semibold">
        {t('billing.run.recent')}
      </h2>
      <ul className="flex flex-col divide-y divide-line">
        {runs.map((r) => (
          <li key={r.id} className="flex flex-wrap justify-between gap-2 py-2">
            <Link to="/invoice-runs/$runId" params={{ runId: r.id }} className="text-brand-text">
              {t('billing.run.title', { date: date(r.through) })}
            </Link>
            <span className="text-sm text-ink-muted">
              {t('billing.run.counts', { drafts: number(r.drafts), issued: number(r.invoices) })}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function InvoicesPage() {
  const { t, money, date } = useI18n();
  const { can } = useAuth();
  const clientName = useClientName();
  const [status, setStatus] = useState<Status>('');
  const [dialog, setDialog] = useState<'run' | 'invoice' | null>(null);
  const query = $api.useQuery('get', '/api/v1/invoices', { params: { query: { 'filter[status]': status } } });
  const error: unknown = query.error;
  const draft = can('finance.invoices:draft');
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('billing.title')}</h1>
        {draft ? (
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setDialog('invoice')}>
              <Icon name="plus" />
              {t('billing.new')}
            </Button>
            <Button variant="primary" onClick={() => setDialog('run')}>
              <Icon name="play" />
              {t('billing.run.new')}
            </Button>
          </div>
        ) : null}
      </div>
      <BillingNav />
      {draft ? <Runs /> : null}
      <SelectField
        id="invoice-status"
        label={t('commercial.status')}
        className="mb-4 max-w-60"
        value={status}
        options={[
          { value: '', label: t('billing.allStatuses') },
          ...STATUSES.map((s) => ({ value: s, label: t(`billing.status.${s}`) })),
        ]}
        onChange={(e) => setStatus(e.target.value as Status)}
      />
      <DataGrid
        label={t('billing.title')}
        rows={query.data}
        getRowId={(i) => i.id}
        status={
          query.isPending
            ? 'loading'
            : error instanceof ProblemError && error.status === 403
              ? 'forbidden'
              : query.isError
                ? 'error'
                : 'ready'
        }
        error={{ message: problemMessage(error, t('state.error.title')) }}
        onRetry={() => void query.refetch()}
        forbiddenWho={t('clients.noPermission.who')}
        empty={<p>{t('billing.empty')}</p>}
        columns={[
          {
            id: 'number',
            header: t('commercial.number'),
            cell: (i) => (
              <Link to="/invoices/$invoiceId" params={{ invoiceId: i.id }} className="font-medium text-brand-text">
                {i.number ? (
                  <bdi className="ns-code">{i.number}</bdi>
                ) : (
                  t('billing.draftOf', { name: i.agreement_number })
                )}
              </Link>
            ),
          },
          { id: 'client', header: t('commercial.client'), cell: (i) => <bdi>{clientName(i)}</bdi> },
          { id: 'status', header: t('commercial.status'), cell: (i) => <InvoiceStatus invoice={i} /> },
          {
            id: 'total',
            header: t('commercial.total'),
            align: 'end',
            cell: (i) => <span className="ns-tabular">{money(i.total_minor, i.currency)}</span>,
          },
          {
            id: 'owed',
            header: t('billing.owed'),
            align: 'end',
            cell: (i) =>
              i.owed_minor ? (
                <span className="ns-tabular">{money(i.owed_minor, i.currency)}</span>
              ) : (
                <span className="text-ink-muted">—</span>
              ),
          },
          {
            id: 'due',
            header: t('billing.due'),
            cell: (i) => (i.due_date ? date(i.due_date) : <Issues invoice={i} />),
          },
        ]}
      />
      {dialog === 'run' ? <RunDialog onClose={() => setDialog(null)} /> : null}
      {dialog === 'invoice' ? <InvoiceDialog onClose={() => setDialog(null)} /> : null}
    </>
  );
}
