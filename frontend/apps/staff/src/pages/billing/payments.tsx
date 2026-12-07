/** Payments (S-53): what clients owe by how late it is, recording money received and settling invoices with it (L-14). */
import { $api, api } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, DataGrid, Dialog, Icon, SelectField, StatusBadge, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors, lockHeader } from '../commercial/shared';
import { nameIn, toMajor, toMinor } from '../pipeline/shared';
import { today } from '../time/task';
import { BillingNav, useClientName, type InvoiceRow, type Payment } from './shared';

const METHODS = ['transfer', 'cheque', 'cash', 'card', 'wallet', 'other'] as const;
type Parts = Record<string, string>; // invoice -> amount as typed

/** Oldest invoices first, until the money runs out. */
function oldestFirst(invoices: Payable[], amount: number, currency: string): Parts {
  const out: Parts = {};
  let left = amount;
  for (const i of invoices) {
    const part = Math.min(left, i.owed);
    if (part > 0) out[i.id] = toMajor(part, currency);
    left -= part;
  }
  return out;
}

interface Payable {
  id: string;
  number: string;
  due: string | null;
  owed: number;
}

const payable = (i: InvoiceRow): Payable => ({ id: i.id, number: i.number, due: i.due_date, owed: i.owed_minor });

const toAllocations = (parts: Parts, invoices: Payable[], currency: string) =>
  invoices
    .map((i) => ({ invoice_id: i.id, amount_minor: toMinor(parts[i.id] ?? '', currency) ?? -1 }))
    .filter((a) => a.amount_minor !== 0);

function Allocations({
  invoices,
  parts,
  onChange,
  currency,
  amount,
  errors,
}: {
  invoices: Payable[];
  parts: Parts;
  onChange: (parts: Parts) => void;
  currency: string;
  amount: number;
  errors: Record<string, string>;
}) {
  const { t, money, date } = useI18n();
  const wanted = toAllocations(parts, invoices, currency);
  const left = amount - wanted.reduce((sum, a) => sum + Math.max(a.amount_minor, 0), 0);
  return (
    <fieldset className="flex flex-col gap-3">
      <legend className="mb-2 font-semibold">{t('billing.pay.settles')}</legend>
      {invoices.length === 0 ? <p className="text-ink-muted">{t('billing.pay.nothingOwed')}</p> : null}
      {invoices.map((i) => {
        const at = wanted.findIndex((a) => a.invoice_id === i.id);
        const typed = toMinor(parts[i.id] ?? '', currency);
        const error =
          typed === null
            ? t('crm.error.invalid')
            : (errors[`allocations[${at}].amount_minor`] ?? errors[`allocations[${at}].invoice_id`]);
        return (
          <TextField
            key={i.id}
            id={`part-${i.id}`}
            label={i.number}
            hint={
              i.due
                ? t('billing.pay.owedSince', { amount: money(i.owed, currency), date: date(i.due) })
                : money(i.owed, currency)
            }
            inputMode="decimal"
            value={parts[i.id] ?? ''}
            error={error}
            onChange={(e) => onChange({ ...parts, [i.id]: e.target.value })}
          />
        );
      })}
      {errors.allocations ? (
        <p role="alert" className="text-danger">
          {errors.allocations}
        </p>
      ) : left > 0 ? (
        <p role="status" className="text-ink-secondary">
          {t('billing.pay.left', { amount: money(left, currency) })}
        </p>
      ) : null}
    </fieldset>
  );
}

export function RecordPayment({ invoice, onClose }: { invoice?: InvoiceRow; onClose: () => void }) {
  const { t, locale } = useI18n();
  const clientName = useClientName();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({
    company: invoice?.company_id ?? '',
    amount: invoice ? toMajor(invoice.owed_minor, invoice.currency) : '',
    currency: invoice?.currency ?? '',
    entity: invoice?.legal_entity_id ?? '',
    received: today(),
    method: 'transfer' as (typeof METHODS)[number],
    reference: '',
    note: '',
  });
  const [typed, setTyped] = useState<Parts | null>(
    invoice ? { [invoice.id]: toMajor(invoice.owed_minor, invoice.currency) } : null,
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const companies = $api.useQuery(
    'get',
    '/api/v1/companies',
    { params: { query: { limit: 200 } } },
    { enabled: !invoice },
  );
  const entities = $api.useQuery('get', '/api/v1/finance/legal-entities');
  const unpaid = $api.useQuery(
    'get',
    '/api/v1/invoices',
    { params: { query: { 'filter[status]': 'unpaid', 'filter[company]': form.company } } },
    { enabled: form.company !== '' },
  );
  const open = [...(unpaid.data ?? [])].sort((a, b) => (a.due_date ?? '').localeCompare(b.due_date ?? ''));
  const active = (entities.data ?? []).filter((e) => !e.archived);
  const entity = form.entity || open[0]?.legal_entity_id || active[0]?.id || '';
  const base = active.find((e) => e.id === entity)?.base_currency ?? '';
  const currencies = [...new Set([...open.map((i) => i.currency), base, form.currency])].filter(Boolean);
  const currency = form.currency || currencies[0] || '';
  const invoices = open.filter((i) => i.currency === currency && i.legal_entity_id === entity).map(payable);
  const amount = toMinor(form.amount, currency) ?? 0;
  const parts = typed ?? oldestFirst(invoices, amount, currency);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    const missing = {
      ...(form.company ? {} : { company_id: t('crm.error.required') }),
      ...(amount > 0 ? {} : { amount_minor: t('crm.error.required') }),
      ...(form.reference.trim() ? {} : { reference: t('crm.error.required') }),
    };
    setErrors(missing);
    const allocations = toAllocations(parts, invoices, currency);
    if (Object.keys(missing).length > 0 || allocations.some((a) => a.amount_minor < 0)) return;
    setBusy(true);
    try {
      await api.POST('/api/v1/payments', {
        body: {
          company_id: form.company,
          legal_entity_id: entity,
          currency,
          amount_minor: amount,
          received_on: form.received,
          method: form.method,
          reference: form.reference,
          note: form.note,
          allocations,
        },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={t('billing.pay.record')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        {invoice ? (
          <p className="text-ink-secondary">
            <bdi>{clientName(invoice)}</bdi>
          </p>
        ) : (
          <SelectField
            id="pay-client"
            label={t('commercial.client')}
            required
            value={form.company}
            error={errors.company_id}
            options={[
              { value: '', label: t('billing.pay.chooseClient') },
              ...(companies.data?.items ?? []).map((c) => ({
                value: c.id,
                label: nameIn(c.name, locale),
              })),
            ]}
            onChange={(e) => {
              setForm({ ...form, company: e.target.value, currency: '', entity: '' });
              setTyped(null);
            }}
          />
        )}
        {active.length > 1 && !invoice ? (
          <SelectField
            id="pay-entity"
            label={t('billing.entity')}
            value={entity}
            options={active.map((e) => ({
              value: e.id,
              label: locale === 'ar' ? e.name_ar || e.name_en : e.name_en || e.name_ar,
            }))}
            onChange={(e) => {
              setForm({ ...form, entity: e.target.value, currency: '' });
              setTyped(null);
            }}
          />
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="pay-amount"
            label={t('billing.pay.amount')}
            required
            inputMode="decimal"
            value={form.amount}
            error={errors.amount_minor}
            onChange={(e) => setForm({ ...form, amount: e.target.value })}
          />
          <SelectField
            id="pay-currency"
            label={t('billing.pay.currency')}
            value={currency}
            error={errors.currency}
            disabled={Boolean(invoice)}
            options={currencies.map((c) => ({ value: c, label: c }))}
            onChange={(e) => {
              setForm({ ...form, currency: e.target.value });
              setTyped(null);
            }}
          />
          <TextField
            id="pay-date"
            type="date"
            label={t('billing.pay.received')}
            value={form.received}
            max={today()}
            error={errors.received_on}
            onChange={(e) => setForm({ ...form, received: e.target.value })}
          />
          <SelectField
            id="pay-method"
            label={t('billing.pay.method')}
            value={form.method}
            options={METHODS.map((m) => ({ value: m, label: t(`billing.pay.method.${m}`) }))}
            onChange={(e) => setForm({ ...form, method: METHODS.find((m) => m === e.target.value) ?? 'other' })}
          />
        </div>
        <TextField
          id="pay-reference"
          label={t('billing.pay.reference')}
          hint={t('billing.pay.referenceHint')}
          required
          value={form.reference}
          error={errors.reference}
          onChange={(e) => setForm({ ...form, reference: e.target.value })}
        />
        {form.company && unpaid.isSuccess ? (
          <Allocations
            invoices={invoices}
            parts={parts}
            onChange={setTyped}
            currency={currency}
            amount={amount}
            errors={errors}
          />
        ) : null}
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary" disabled={busy || (form.company !== '' && unpaid.isPending)}>
            {t('billing.pay.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function PaymentDialog({ payment, onClose }: { payment: Payment; onClose: () => void }) {
  const { t, money, date } = useI18n();
  const clientName = useClientName();
  const queryClient = useQueryClient();
  const { currency } = payment;
  const [parts, setParts] = useState<Parts>(
    Object.fromEntries(payment.allocations.map((a) => [a.invoice_id, toMajor(a.amount_minor, currency)])),
  );
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const unpaid = $api.useQuery(
    'get',
    '/api/v1/invoices',
    { params: { query: { 'filter[status]': 'unpaid', 'filter[company]': payment.company_id } } },
    { enabled: payment.can_manage },
  );
  const open = (unpaid.data ?? []).filter(
    (i) => i.currency === currency && i.legal_entity_id === payment.legal_entity_id,
  );
  // What this payment already settles can be given back to the same invoice.
  const invoices: Payable[] = [
    ...payment.allocations.map((a) => {
      const row = open.find((i) => i.id === a.invoice_id);
      return {
        id: a.invoice_id,
        number: a.number,
        due: row?.due_date ?? null,
        owed: a.amount_minor + (row?.owed_minor ?? 0),
      };
    }),
    ...open.filter((i) => !payment.allocations.some((a) => a.invoice_id === i.id)).map(payable),
  ];
  const params = { path: { payment_id: payment.id }, header: lockHeader(payment.version) };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    const allocations = toAllocations(parts, invoices, currency);
    if (!cancelling && allocations.some((a) => a.amount_minor < 0)) return;
    if (cancelling && !reason.trim()) {
      setErrors({ reason: t('crm.error.required') });
      return;
    }
    try {
      if (cancelling) await api.POST('/api/v1/payments/{payment_id}/cancel', { params, body: { reason } });
      else await api.PUT('/api/v1/payments/{payment_id}/allocations', { params, body: { allocations } });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(o) => !o && onClose()}
      title={t(cancelling ? 'billing.pay.cancel' : 'billing.pay.title', { reference: payment.reference })}
      {...(cancelling ? { description: t('billing.pay.cancelHelp') } : {})}
    >
      <form onSubmit={(e) => void save(e)} className="flex flex-col gap-4" noValidate>
        {cancelling ? (
          <TextField
            id="pay-cancel-reason"
            label={t('billing.reason')}
            required
            value={reason}
            error={errors.reason}
            onChange={(e) => setReason(e.target.value)}
          />
        ) : (
          <>
            <p>
              <bdi>{clientName(payment)}</bdi> · {money(payment.amount_minor, currency)} ·{' '}
              {t(`billing.pay.method.${payment.method}`)} · {date(payment.received_on)}
            </p>
            {payment.void_reason ? (
              <p className="text-ink-secondary">
                {t('billing.pay.cancelled')}: <bdi>{payment.void_reason}</bdi>
              </p>
            ) : payment.can_manage ? (
              <Allocations
                invoices={invoices}
                parts={parts}
                onChange={setParts}
                currency={currency}
                amount={payment.amount_minor}
                errors={errors}
              />
            ) : (
              <ul className="flex flex-col gap-1">
                {payment.allocations.map((a) => (
                  <li key={a.invoice_id} className="flex justify-between gap-2">
                    <bdi className="ns-code">{a.number}</bdi>
                    <span className="ns-tabular">{money(a.amount_minor, currency)}</span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        {payment.can_manage ? (
          <div className="flex flex-wrap justify-end gap-2">
            {cancelling ? null : (
              <Button type="button" variant="ghost" onClick={() => setCancelling(true)}>
                {t('billing.pay.cancel')}
              </Button>
            )}
            <Button type="submit" variant={cancelling ? 'danger' : 'primary'}>
              {t(cancelling ? 'billing.pay.cancel' : 'billing.pay.saveParts')}
            </Button>
          </div>
        ) : null}
      </form>
    </Dialog>
  );
}

function Owed() {
  const { t, money } = useI18n();
  const clientName = useClientName();
  const query = $api.useQuery('get', '/api/v1/receivables');
  const amount = (value: number, currency: string) =>
    value ? <span className="ns-tabular">{money(value, currency)}</span> : <span className="text-ink-muted">—</span>;
  return (
    <section aria-labelledby="owed-heading" className="mb-8">
      <h2 id="owed-heading" className="mb-2 text-heading-sm font-semibold">
        {t('billing.owed.title')}
      </h2>
      <DataGrid
        label={t('billing.owed.title')}
        rows={query.data}
        getRowId={(r) => `${r.company_id}-${r.currency}`}
        status={query.isPending ? 'loading' : query.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(query.error, t('state.error.title')) }}
        onRetry={() => void query.refetch()}
        empty={<p>{t('billing.owed.empty')}</p>}
        columns={[
          { id: 'client', header: t('commercial.client'), cell: (r) => <bdi>{clientName(r)}</bdi> },
          ...(['notDue', 'days30', 'days60', 'days90', 'older'] as const).map((name, i) => ({
            id: name,
            header: t(`billing.owed.${name}`),
            align: 'end' as const,
            cell: (r: { buckets_minor: number[]; currency: string }) => amount(r.buckets_minor[i] ?? 0, r.currency),
          })),
          {
            id: 'owed',
            header: t('billing.owed'),
            align: 'end',
            cell: (r) => <strong>{amount(r.owed_minor, r.currency)}</strong>,
          },
          {
            id: 'credit',
            header: t('billing.owed.credit'),
            align: 'end',
            cell: (r) => amount(r.credit_minor, r.currency),
          },
        ]}
      />
    </section>
  );
}

export function PaymentsPage() {
  const { t, money, date } = useI18n();
  const { can } = useAuth();
  const clientName = useClientName();
  const [dialog, setDialog] = useState<'record' | string | null>(null);
  const query = $api.useQuery('get', '/api/v1/payments', { params: { query: {} } });
  const chosen = query.data?.find((p) => p.id === dialog);
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('billing.payments')}</h1>
        {can('finance.payments:manage') ? (
          <Button variant="primary" onClick={() => setDialog('record')}>
            <Icon name="plus" />
            {t('billing.pay.record')}
          </Button>
        ) : null}
      </div>
      <BillingNav />
      <Owed />
      <section aria-labelledby="payments-heading">
        <h2 id="payments-heading" className="mb-2 text-heading-sm font-semibold">
          {t('billing.pay.all')}
        </h2>
        <DataGrid
          label={t('billing.pay.all')}
          rows={query.data}
          getRowId={(p) => p.id}
          status={query.isPending ? 'loading' : query.isError ? 'error' : 'ready'}
          error={{ message: problemMessage(query.error, t('state.error.title')) }}
          onRetry={() => void query.refetch()}
          empty={<p>{t('billing.pay.empty')}</p>}
          columns={[
            {
              id: 'reference',
              header: t('billing.pay.reference'),
              cell: (p) => (
                <button type="button" className="font-medium text-brand-text" onClick={() => setDialog(p.id)}>
                  <bdi className="ns-code">{p.reference}</bdi>
                </button>
              ),
            },
            { id: 'client', header: t('commercial.client'), cell: (p) => <bdi>{clientName(p)}</bdi> },
            { id: 'received', header: t('billing.pay.received'), cell: (p) => date(p.received_on) },
            {
              id: 'amount',
              header: t('billing.pay.amount'),
              align: 'end',
              cell: (p) => <span className="ns-tabular">{money(p.amount_minor, p.currency)}</span>,
            },
            {
              id: 'left',
              header: t('billing.owed.credit'),
              align: 'end',
              cell: (p) =>
                p.void_reason ? (
                  <StatusBadge tone="neutral" label={t('billing.pay.cancelled')} />
                ) : p.left_minor ? (
                  <span className="ns-tabular">{money(p.left_minor, p.currency)}</span>
                ) : (
                  <span className="text-ink-muted">—</span>
                ),
            },
          ]}
        />
      </section>
      {dialog === 'record' ? <RecordPayment onClose={() => setDialog(null)} /> : null}
      {chosen ? <PaymentDialog key={chosen.id} payment={chosen} onClose={() => setDialog(null)} /> : null}
    </>
  );
}
