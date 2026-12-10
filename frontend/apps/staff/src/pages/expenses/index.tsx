/**
 * Expenses (S-54): what people spent, with its receipt, sent for approval. Decided in the approvals inbox; what the
 * client pays back goes on their next invoice (N-10). When AI is on, a photo of the receipt can fill the form
 * (S1.11 part 3): a draft the person checks, never saved by itself.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  Dialog,
  ErrorState,
  Icon,
  LoadingState,
  SelectField,
  StatusBadge,
  TextField,
  type Tone,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { FileField } from '../../app/FileField';
import { problemMessage } from '../../app/forms';
import { fieldErrors, lockHeader } from '../commercial/shared';
import { toMajor, toMinor } from '../pipeline/shared';
import { today } from '../time/task';

type Expense = Schemas['ExpenseOut'];
type Receipt = Schemas['AiReceiptOut'];
const route = getRouteApi('/app/expenses');
const CATEGORIES = ['travel', 'accommodation', 'meals', 'production', 'software', 'printing', 'other'] as const;
const TONES: Record<Expense['status'], Tone> = {
  draft: 'neutral',
  submitted: 'warning',
  approved: 'success',
  rejected: 'danger',
};

function Status({ expense }: { expense: Expense }) {
  const { t } = useI18n();
  return <StatusBadge tone={TONES[expense.status]} label={t(`expenses.status.${expense.status}`)} />;
}

/** Reads the attached receipt into the form. Shown only while AI is ready; nothing is saved until the person saves. */
function ReadReceipt({ fileId, onRead }: { fileId: string; onRead: (receipt: Receipt) => void }) {
  const { t } = useI18n();
  const { can, has } = useAuth();
  const status = $api.useQuery('get', '/api/v1/ai/status', {}, { enabled: can('ai.assistant:use') && has('ai') });
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ error: boolean; text: string } | null>(null);
  if (status.data?.state !== 'ready') return null;

  const read = async () => {
    setBusy(true);
    setNote(null);
    try {
      const { data } = await api.POST('/api/v1/ai/receipts/read', { body: { file_id: fileId } });
      if (!data) return;
      if (data.read_by !== 'none') onRead(data);
      setNote({
        error: false,
        text: t(
          data.read_by === 'model'
            ? 'expenses.read.done'
            : data.read_by === 'text'
              ? 'expenses.read.doneText'
              : 'expenses.read.nothing',
        ),
      });
    } catch (error) {
      const code = (error as { body?: { errors?: { code?: string }[] } } | null)?.body?.errors?.[0]?.code;
      const text =
        code === 'not_a_picture'
          ? t('expenses.read.notPicture')
          : code === 'too_large'
            ? t('expenses.read.tooLarge')
            : problemMessage(error, t('state.error.title'));
      setNote({ error: true, text });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-col items-start gap-2">
      <Button compact busy={busy} disabled={busy} onClick={() => void read()}>
        <Icon name="sparkles" />
        {t('expenses.read.action')}
      </Button>
      {note ? (
        <p
          role={note.error ? 'alert' : 'status'}
          className={note.error ? 'text-sm text-danger' : 'text-sm text-ink-secondary'}
        >
          {note.text}
        </p>
      ) : null}
    </div>
  );
}

function ExpenseForm({ expense, onClose }: { expense: Expense | null; onClose: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const options = $api.useQuery('get', '/api/v1/expenses/options');
  const [saved, setSaved] = useState(expense); // a first save can succeed and its submission fail
  const [form, setForm] = useState({
    description: expense?.description ?? '',
    category: expense?.category ?? ('travel' as (typeof CATEGORIES)[number]),
    spent_on: expense?.spent_on ?? today(),
    amount: expense ? toMajor(expense.amount_minor, expense.currency) : '',
    currency: expense?.currency ?? '',
    project: expense?.project_id ?? '',
    rebill: expense?.rebill ?? false,
    receipt: expense?.receipt_id ?? null,
    reason: expense?.no_receipt_reason ?? '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploading, setUploading] = useState(false);
  const currencies = [...new Set([...(options.data?.currencies ?? []), form.currency])].filter(Boolean);
  const currency = form.currency || currencies[0] || '';
  const projects = options.data?.projects ?? [];
  const forClient = projects.find((p) => p.id === form.project)?.for_client ?? false;

  const run = async (action: () => Promise<unknown>) => {
    setBusy(true);
    setErrors({});
    setFailure(null);
    try {
      await action();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      await queryClient.invalidateQueries();
      setBusy(false);
    }
  };
  const save = (event: FormEvent, submit: boolean) => {
    event.preventDefault();
    const amount = toMinor(form.amount, currency);
    if (!amount) {
      setErrors({ amount_minor: t(amount === null ? 'crm.error.invalid' : 'crm.error.required') });
      return;
    }
    const body = {
      description: form.description,
      category: form.category,
      spent_on: form.spent_on,
      currency,
      amount_minor: amount,
      project_id: form.project || null,
      rebill: form.rebill && forClient,
      receipt_id: form.receipt,
      no_receipt_reason: form.receipt ? '' : form.reason,
    };
    void run(async () => {
      const { data } = saved
        ? await api.PUT('/api/v1/expenses/{expense_id}', {
            params: { path: { expense_id: saved.id }, header: lockHeader(saved.version) },
            body,
          })
        : await api.POST('/api/v1/expenses', { body });
      if (!data) return;
      setSaved(data);
      if (submit)
        await api.POST('/api/v1/expenses/{expense_id}/submit', {
          params: { path: { expense_id: data.id }, header: lockHeader(data.version) },
        });
    });
  };
  const remove = (e: Expense) =>
    void run(() =>
      api.DELETE('/api/v1/expenses/{expense_id}', {
        params: { path: { expense_id: e.id }, header: lockHeader(e.version) },
      }),
    );
  return (
    <form onSubmit={(e) => save(e, true)} className="flex flex-col gap-4" noValidate>
      {expense?.status === 'rejected' ? (
        <p className="text-danger">
          {t('expenses.rejectedBy', { name: expense.decided_by_name })} <bdi>{expense.decision_comment}</bdi>
        </p>
      ) : null}
      <TextField
        id="expense-description"
        label={t('expenses.description')}
        required
        value={form.description}
        error={errors.description}
        onChange={(e) => setForm({ ...form, description: e.target.value })}
      />
      <div className="grid gap-3 sm:grid-cols-2">
        <TextField
          id="expense-amount"
          label={t('expenses.amount')}
          hint={t('expenses.amountHint')}
          required
          inputMode="decimal"
          value={form.amount}
          error={errors.amount_minor}
          onChange={(e) => setForm({ ...form, amount: e.target.value })}
        />
        <SelectField
          id="expense-currency"
          label={t('billing.pay.currency')}
          value={currency}
          error={errors.currency}
          options={currencies.map((c) => ({ value: c, label: c }))}
          onChange={(e) => setForm({ ...form, currency: e.target.value })}
        />
        <TextField
          id="expense-date"
          type="date"
          label={t('expenses.date')}
          max={today()}
          value={form.spent_on}
          error={errors.spent_on}
          onChange={(e) => setForm({ ...form, spent_on: e.target.value })}
        />
        <SelectField
          id="expense-category"
          label={t('expenses.category')}
          value={form.category}
          options={CATEGORIES.map((c) => ({ value: c, label: t(`expenses.category.${c}`) }))}
          onChange={(e) => setForm({ ...form, category: CATEGORIES.find((c) => c === e.target.value) ?? 'other' })}
        />
      </div>
      <SelectField
        id="expense-project"
        label={t('expenses.project')}
        value={form.project}
        error={errors.project_id}
        options={[
          { value: '', label: t('expenses.noProject') },
          ...projects.map((p) => ({ value: p.id, label: p.name })),
        ]}
        onChange={(e) => setForm({ ...form, project: e.target.value })}
      />
      {forClient ? (
        <label className="flex items-start gap-2">
          <input
            type="checkbox"
            className="mt-1"
            checked={form.rebill}
            onChange={(e) => setForm({ ...form, rebill: e.target.checked })}
          />
          <span>{t('expenses.rebill')}</span>
        </label>
      ) : null}
      <FileField
        id="expense-receipt"
        label={t('expenses.receipt')}
        context="expenses.receipts"
        accept="application/pdf,image/jpeg,image/png"
        value={form.receipt}
        error={errors.receipt_id}
        onChange={(receipt) => setForm((f) => ({ ...f, receipt }))}
        onBusy={setUploading}
      />
      {form.receipt ? (
        <ReadReceipt
          fileId={form.receipt}
          onRead={(r) =>
            setForm((f) => ({
              ...f,
              description: f.description || r.merchant,
              amount: r.amount || f.amount,
              currency: r.currency && currencies.includes(r.currency) ? r.currency : f.currency,
              spent_on: r.spent_on || f.spent_on,
              category: CATEGORIES.find((c) => c === r.category) ?? f.category,
            }))
          }
        />
      ) : null}
      {form.receipt ? null : (
        <TextField
          id="expense-reason"
          label={t('expenses.noReceipt')}
          value={form.reason}
          onChange={(e) => setForm({ ...form, reason: e.target.value })}
        />
      )}
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {saved ? (
          <Button variant="ghost" disabled={busy} onClick={() => remove(saved)}>
            {t('expenses.remove')}
          </Button>
        ) : null}
        <Button disabled={busy || uploading} onClick={(e) => save(e, false)}>
          {t('expenses.saveDraft')}
        </Button>
        <Button type="submit" variant="primary" disabled={busy || uploading}>
          {t('expenses.submit')}
        </Button>
      </div>
    </form>
  );
}

function Details({ expense, onClose }: { expense: Expense; onClose: () => void }) {
  const { t, money, date } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const recall = async () => {
    try {
      await api.POST('/api/v1/expenses/{expense_id}/recall', {
        params: { path: { expense_id: expense.id }, header: lockHeader(expense.version) },
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const facts: [string, string][] = [
    [t('expenses.person'), expense.person_name],
    [t('expenses.amount'), money(expense.amount_minor, expense.currency)],
    [t('expenses.date'), date(expense.spent_on)],
    [t('expenses.category'), t(`expenses.category.${expense.category}`)],
    [t('expenses.project'), expense.project_name || t('expenses.noProject')],
    ...(expense.rebill
      ? [[t('expenses.client'), t(expense.billed ? 'expenses.billed' : 'expenses.toBill')] as [string, string]]
      : []),
    ...(expense.receipt_id ? [] : [[t('expenses.noReceipt'), expense.no_receipt_reason] as [string, string]]),
  ];
  return (
    <div className="flex flex-col gap-4">
      <div>
        <Status expense={expense} />
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
        {facts.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-ink-muted">{label}</dt>
            <dd>
              <bdi>{value}</bdi>
            </dd>
          </div>
        ))}
      </dl>
      {expense.decided_by_name ? (
        <p className="text-ink-secondary">
          {t(expense.status === 'rejected' ? 'expenses.rejectedBy' : 'expenses.approvedBy', {
            name: expense.decided_by_name,
          })}{' '}
          <bdi>{expense.decision_comment}</bdi>
        </p>
      ) : null}
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {expense.receipt_id ? (
          <Button asChild>
            <a href={`/api/v1/files/${expense.receipt_id}/download`} target="_blank" rel="noopener">
              <Icon name="download" />
              {t('expenses.receipt')}
            </a>
          </Button>
        ) : null}
        {expense.can_recall ? <Button onClick={() => void recall()}>{t('expenses.recall')}</Button> : null}
        {expense.can_decide ? (
          <Button asChild variant="primary">
            <Link to="/approvals">{t('expenses.decide')}</Link>
          </Button>
        ) : (
          <Button onClick={onClose}>{t('common.close')}</Button>
        )}
      </div>
    </div>
  );
}

function ExpenseDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useI18n();
  const query = $api.useQuery('get', '/api/v1/expenses/{expense_id}', { params: { path: { expense_id: id } } });
  const expense = query.data;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={expense?.description ?? t('expenses.one')}>
      {query.isPending ? (
        <LoadingState />
      ) : !expense ? (
        <ErrorState
          message={problemMessage(query.error, t('state.error.title'))}
          onRetry={() => void query.refetch()}
        />
      ) : expense.can_edit ? (
        <ExpenseForm expense={expense} onClose={onClose} />
      ) : (
        <Details expense={expense} onClose={onClose} />
      )}
    </Dialog>
  );
}

function List({ view, title, empty }: { view: 'own' | 'others'; title: string; empty: string }) {
  const { t, money, date } = useI18n();
  const query = $api.useQuery('get', '/api/v1/expenses', { params: { query: { view } } });
  return (
    <section aria-label={title}>
      <h2 className="mb-2 text-heading-sm font-semibold">{title}</h2>
      <DataGrid
        label={title}
        rows={query.data}
        getRowId={(e) => e.id}
        status={query.isPending ? 'loading' : query.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(query.error, t('state.error.title')) }}
        onRetry={() => void query.refetch()}
        empty={<p>{empty}</p>}
        columns={[
          {
            id: 'description',
            header: t('expenses.description'),
            cell: (e) => (
              <Link to="/expenses" search={{ expense: e.id }} className="font-medium text-brand-text">
                <bdi>{e.description}</bdi>
              </Link>
            ),
          },
          ...(view === 'others'
            ? [{ id: 'person', header: t('expenses.person'), cell: (e: Expense) => <bdi>{e.person_name}</bdi> }]
            : []),
          { id: 'date', header: t('expenses.date'), cell: (e) => date(e.spent_on) },
          {
            id: 'project',
            header: t('expenses.project'),
            cell: (e) =>
              e.project_name ? (
                <span className="flex flex-col">
                  <bdi>{e.project_name}</bdi>
                  {e.rebill ? (
                    <span className="text-sm text-ink-muted">
                      {t(e.billed ? 'expenses.billed' : 'expenses.toBill')}
                    </span>
                  ) : null}
                </span>
              ) : (
                <span className="text-ink-muted">—</span>
              ),
          },
          {
            id: 'amount',
            header: t('expenses.amount'),
            align: 'end',
            cell: (e) => <span className="ns-tabular">{money(e.amount_minor, e.currency)}</span>,
          },
          { id: 'status', header: t('expenses.status'), cell: (e) => <Status expense={e} /> },
        ]}
      />
    </section>
  );
}

export function ExpensesPage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const { expense } = route.useSearch();
  const [adding, setAdding] = useState(false);
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('expenses.title')}</h1>
        {can('finance.expenses:submit') ? (
          <Button variant="primary" onClick={() => setAdding(true)}>
            <Icon name="plus" />
            {t('expenses.new')}
          </Button>
        ) : null}
      </div>
      <div className="flex flex-col gap-8">
        {can('finance.expenses:submit') ? (
          <List view="own" title={t('expenses.mine')} empty={t('expenses.mineEmpty')} />
        ) : null}
        {can('finance.expenses:approve') || !can('finance.expenses:submit') ? (
          <List view="others" title={t('expenses.others')} empty={t('expenses.othersEmpty')} />
        ) : null}
      </div>
      {adding ? (
        <Dialog open onOpenChange={(o) => !o && setAdding(false)} title={t('expenses.new')}>
          <ExpenseForm expense={null} onClose={() => setAdding(false)} />
        </Dialog>
      ) : null}
      {expense ? <ExpenseDialog id={expense} onClose={() => void navigate({ to: '/expenses', search: {} })} /> : null}
    </>
  );
}
