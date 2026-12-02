/**
 * Sales organization (ADR-0029): the clients-by-team report and the structure (departments, groups, teams), with
 * the actions the viewer's leadership allows. The server enforces every rule; the page only hides what would fail.
 */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  Dialog,
  EmptyState,
  Icon,
  LoadingState,
  Menu,
  SelectField,
  StatusBadge,
  TextField,
  type GridColumn,
  type MenuItem,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { errorMessage } from '../clients/shared';
import { toMajor, toMinor } from '../pipeline/shared';

type Unit = Schemas['UnitOut'];
type Counts = Schemas['UnitCountsOut'];
type Action =
  | { type: 'create'; parent: Unit | null }
  | { type: 'rename' | 'move' | 'person' | 'appoint' | 'delegate' | 'people'; unit: Unit };

const unitName = (u: { name_en: string; name_ar: string }, locale: string) =>
  (locale === 'ar' ? u.name_ar || u.name_en : u.name_en || u.name_ar) || '';

function useFailure() {
  const { t } = useI18n();
  const [failure, setFailure] = useState<string | null>(null);
  const capture = (error: unknown) => {
    if (error instanceof ProblemError && error.body.errors?.length) {
      setFailure(error.body.errors.map((e) => errorMessage(e.code, t)).join(' '));
    } else setFailure(problemMessage(error, t('state.error.title')));
  };
  return { failure, setFailure, capture };
}

function ActionDialog({
  title,
  onClose,
  onSubmit,
  children,
  submitLabel,
}: {
  title: string;
  onClose: () => void;
  onSubmit: () => Promise<void>;
  children: ReactNode;
  submitLabel: string;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { failure, setFailure, capture } = useFailure();
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setFailure(null);
    try {
      await onSubmit();
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      capture(error);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={title}>
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        {failure ? (
          <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
            {failure}
          </p>
        ) : null}
        {children}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={busy}>
            {submitLabel}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function PersonSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t } = useI18n();
  const people = $api.useQuery('get', '/api/v1/org/people');
  const options = (people.data ?? []).map((p) => ({ value: p.member.id, label: p.member.email }));
  return (
    <SelectField
      id="sales-person"
      label={t('sales.field.person')}
      value={value}
      options={[{ value: '', label: '—' }, ...options]}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function Actions({ action, units, onClose }: { action: Action; units: Unit[]; onClose: () => void }) {
  const { t, locale } = useI18n();
  const [nameEn, setNameEn] = useState(action.type === 'rename' ? action.unit.name_en : '');
  const [nameAr, setNameAr] = useState(action.type === 'rename' ? action.unit.name_ar : '');
  const [kind, setKind] = useState(action.type === 'create' && !action.parent ? 'department' : 'team');
  const [parent, setParent] = useState('');
  const [person, setPerson] = useState('');
  const [records, setRecords] = useState<'follow' | 'keep'>('follow');
  const [until, setUntil] = useState('');
  const names = (
    <>
      <TextField
        id="unit-name-en"
        label={t('client.field.nameEn')}
        dir="ltr"
        value={nameEn}
        onChange={(e) => setNameEn(e.target.value)}
      />
      <TextField
        id="unit-name-ar"
        label={t('client.field.nameAr')}
        dir="rtl"
        lang="ar"
        value={nameAr}
        onChange={(e) => setNameAr(e.target.value)}
      />
    </>
  );
  if (action.type === 'create') {
    const isRoot = !action.parent;
    return (
      <ActionDialog
        title={t(isRoot ? 'sales.action.addDepartment' : 'sales.action.addUnit')}
        submitLabel={t('client.save')}
        onClose={onClose}
        onSubmit={async () => {
          await api.POST('/api/v1/org/units', {
            body: isRoot
              ? { kind: 'department', function: 'sales', name_en: nameEn, name_ar: nameAr }
              : { kind, function: '', parent_id: action.parent?.id ?? null, name_en: nameEn, name_ar: nameAr },
          });
        }}
      >
        {isRoot ? null : (
          <SelectField
            id="unit-kind"
            label={t('sales.field.kind')}
            value={kind}
            options={(['group', 'team'] as const).map((k) => ({ value: k, label: t(`sales.kind.${k}`) }))}
            onChange={(e) => setKind(e.target.value)}
          />
        )}
        {names}
      </ActionDialog>
    );
  }
  const unit = action.unit;
  const label = unitName(unit, locale);
  if (action.type === 'rename') {
    return (
      <ActionDialog
        title={t('sales.action.rename')}
        submitLabel={t('client.save')}
        onClose={onClose}
        onSubmit={async () => {
          await api.PATCH('/api/v1/org/units/{unit_id}', {
            params: { path: { unit_id: unit.id } },
            body: { name_en: nameEn, name_ar: nameAr },
          });
        }}
      >
        {names}
      </ActionDialog>
    );
  }
  if (action.type === 'move') {
    const targets = units.filter((u) => u.can_manage && u.kind !== 'team' && u.id !== unit.id);
    return (
      <ActionDialog
        title={`${t('sales.action.move')}: ${label}`}
        submitLabel={t('client.save')}
        onClose={onClose}
        onSubmit={async () => {
          await api.PATCH('/api/v1/org/units/{unit_id}', {
            params: { path: { unit_id: unit.id } },
            body: { parent_id: parent },
          });
        }}
      >
        <SelectField
          id="unit-parent"
          label={t('sales.field.parent')}
          value={parent}
          options={[{ value: '', label: '—' }, ...targets.map((u) => ({ value: u.id, label: unitName(u, locale) }))]}
          onChange={(e) => setParent(e.target.value)}
        />
      </ActionDialog>
    );
  }
  if (action.type === 'person') {
    return (
      <ActionDialog
        title={`${t('sales.action.addPerson')}: ${label}`}
        submitLabel={t('client.save')}
        onClose={onClose}
        onSubmit={async () => {
          await api.POST('/api/v1/org/units/{unit_id}/members', {
            params: { path: { unit_id: unit.id } },
            body: { membership_id: person, records },
          });
        }}
      >
        <PersonSelect value={person} onChange={setPerson} />
        <SelectField
          id="unit-records"
          label={t('sales.field.records')}
          value={records}
          options={[
            { value: 'follow', label: t('sales.records.follow') },
            { value: 'keep', label: t('sales.records.keep') },
          ]}
          onChange={(e) => setRecords(e.target.value === 'keep' ? 'keep' : 'follow')}
        />
      </ActionDialog>
    );
  }
  if (action.type === 'appoint' || action.type === 'delegate') {
    const delegating = action.type === 'delegate';
    return (
      <ActionDialog
        title={`${t(delegating ? 'sales.action.delegate' : 'sales.action.appoint')}: ${label}`}
        submitLabel={t('client.save')}
        onClose={onClose}
        onSubmit={async () => {
          const path = { unit_id: unit.id };
          if (delegating) {
            await api.POST('/api/v1/org/units/{unit_id}/delegations', {
              params: { path },
              body: { membership_id: person, ends_at: new Date(`${until}T23:59:00`).toISOString() },
            });
          } else {
            await api.POST('/api/v1/org/units/{unit_id}/leaders', {
              params: { path },
              body: { membership_id: person },
            });
          }
        }}
      >
        <PersonSelect value={person} onChange={setPerson} />
        {delegating ? (
          <TextField
            id="delegate-until"
            type="date"
            label={t('sales.field.until')}
            hint={t('sales.delegate.hint')}
            value={until}
            onChange={(e) => setUntil(e.target.value)}
          />
        ) : null}
      </ActionDialog>
    );
  }
  return <People unit={unit} onClose={onClose} />;
}

function People({ unit, onClose }: { unit: Unit; onClose: () => void }) {
  const { t, locale, date } = useI18n();
  const queryClient = useQueryClient();
  const members = $api.useQuery('get', '/api/v1/org/units/{unit_id}/members', {
    params: { path: { unit_id: unit.id } },
  });
  const remove = async (membershipId: string) => {
    await api.DELETE('/api/v1/org/units/{unit_id}/members/{membership_id}', {
      params: { path: { unit_id: unit.id, membership_id: membershipId } },
    });
    await queryClient.invalidateQueries();
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('sales.people.title', { name: unitName(unit, locale) })}
    >
      {members.isPending ? (
        <LoadingState />
      ) : (members.data ?? []).length === 0 ? (
        <p className="text-ink-secondary">{t('sales.people.empty')}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {(members.data ?? []).map((m) => (
            <li key={m.member.id} className="flex items-center justify-between gap-3 py-2">
              <span className="flex min-w-0 flex-col">
                <bdi className="truncate">{m.member.name}</bdi>
                <span className="text-sm text-ink-muted">{t('sales.people.since', { date: date(m.since) })}</span>
              </span>
              {unit.can_manage ? (
                <Button
                  variant="ghost"
                  compact
                  aria-label={t('sales.action.remove', { name: m.member.name })}
                  onClick={() => void remove(m.member.id)}
                >
                  <Icon name="close" />
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </Dialog>
  );
}

function UnitRow({ unit, me, onAction }: { unit: Unit; me: string | undefined; onAction: (a: Action) => void }) {
  const { t, locale, date } = useI18n();
  const queryClient = useQueryClient();
  const name = unitName(unit, locale);
  const iLead = unit.leaders.some((l) => l.member.id === me && l.kind === 'lead');
  const items: MenuItem[] = [];
  if (unit.full)
    items.push({ key: 'people', label: t('sales.action.people'), onSelect: () => onAction({ type: 'people', unit }) });
  if (unit.can_manage) {
    if (unit.kind !== 'team')
      items.push({
        key: 'add',
        label: t('sales.action.addUnit'),
        onSelect: () => onAction({ type: 'create', parent: unit }),
      });
    items.push(
      { key: 'person', label: t('sales.action.addPerson'), onSelect: () => onAction({ type: 'person', unit }) },
      { key: 'rename', label: t('sales.action.rename'), onSelect: () => onAction({ type: 'rename', unit }) },
    );
    if (!iLead) {
      items.push({
        key: 'appoint',
        label: t('sales.action.appoint'),
        onSelect: () => onAction({ type: 'appoint', unit }),
      });
      if (unit.kind !== 'department')
        items.push({ key: 'move', label: t('sales.action.move'), onSelect: () => onAction({ type: 'move', unit }) });
    }
  }
  if (iLead)
    items.push({
      key: 'delegate',
      label: t('sales.action.delegate'),
      onSelect: () => onAction({ type: 'delegate', unit }),
    });
  const end = async (id: string) => {
    await api.DELETE('/api/v1/org/leaderships/{leadership_id}', { params: { path: { leadership_id: id } } });
    await queryClient.invalidateQueries();
  };
  return (
    <li
      className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3"
      style={{ paddingInlineStart: `${(unit.depth - 1) * 1.5}rem` }}
    >
      {/* The name area keeps a minimum width; on narrow screens the leaders wrap below instead of overlapping. */}
      <span className="flex min-w-0 flex-[1_1_14rem] flex-wrap items-center gap-2">
        <Icon
          name={unit.kind === 'team' ? 'users' : unit.kind === 'group' ? 'network' : 'building'}
          className="shrink-0 text-ink-muted"
        />
        <bdi className="font-medium">{name}</bdi>
        <span className="shrink-0">
          <StatusBadge
            tone={unit.function === 'sales' ? 'info' : 'neutral'}
            label={unit.function === 'sales' ? t('sales.function.sales') : t(`sales.kind.${unit.kind}` as MessageKey)}
          />
        </span>
      </span>
      {unit.full ? (
        <span className="flex flex-wrap items-center gap-2 text-sm text-ink-secondary">
          {unit.leaders.length === 0 ? <span>{t('sales.vacant')}</span> : null}
          {unit.leaders.map((l) => (
            <span key={l.id} className="inline-flex items-center gap-1 rounded-sm border border-line px-2 py-0.5">
              <bdi>
                {l.kind === 'lead'
                  ? t('sales.lead', { name: l.member.name })
                  : t('sales.delegate', { name: l.member.name, date: l.ends_at ? date(l.ends_at) : '' })}
              </bdi>
              {unit.can_manage || l.member.id === me ? (
                <button
                  type="button"
                  className="rounded-sm p-0.5 hover:bg-hover"
                  aria-label={t('sales.action.end', { name: l.member.name })}
                  onClick={() => void end(l.id)}
                >
                  <Icon name="close" size={14} />
                </button>
              ) : null}
            </span>
          ))}
          <span className="ns-tabular">{t('sales.members', { count: unit.members_count })}</span>
        </span>
      ) : null}
      {items.length ? (
        <span className="ms-auto">
          <Menu
            label={t('sales.actions', { name })}
            trigger={
              <Button variant="ghost" compact aria-label={t('sales.actions', { name })}>
                <Icon name="chevronDown" />
              </Button>
            }
            items={items}
          />
        </span>
      ) : null}
    </li>
  );
}

function Report() {
  const { t, locale, number } = useI18n();
  const report = $api.useQuery('get', '/api/v1/sales/reports/clients');
  const columns = useMemo<GridColumn<Counts>[]>(
    () => [
      {
        id: 'team',
        header: t('sales.report.team'),
        cell: (r) =>
          r.team ? (
            <bdi>{(locale === 'ar' ? r.team.name.ar || r.team.name.en : r.team.name.en || r.team.name.ar) || ''}</bdi>
          ) : (
            t('sales.report.unassigned')
          ),
      },
      {
        id: 'prospect',
        header: t('clients.lifecycle.prospect'),
        align: 'end',
        cell: (r) => <span className="ns-tabular">{number(r.prospect)}</span>,
      },
      {
        id: 'client',
        header: t('clients.lifecycle.client'),
        align: 'end',
        cell: (r) => <span className="ns-tabular">{number(r.client)}</span>,
      },
      {
        id: 'former',
        header: t('clients.lifecycle.former'),
        align: 'end',
        cell: (r) => <span className="ns-tabular">{number(r.former)}</span>,
      },
      {
        id: 'total',
        header: t('sales.report.total'),
        align: 'end',
        cell: (r) => <span className="ns-tabular font-semibold">{number(r.total)}</span>,
      },
    ],
    [t, locale, number],
  );
  return (
    <section aria-labelledby="sales-report" className="flex flex-col gap-3">
      <h2 id="sales-report" className="text-heading-sm font-semibold">
        {t('sales.report.title')}
      </h2>
      <DataGrid
        label={t('sales.report.title')}
        columns={columns}
        rows={report.data}
        getRowId={(r) => r.team?.id ?? 'unassigned'}
        status={report.isPending ? 'loading' : report.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(report.error, t('state.error.title')) }}
        onRetry={() => void report.refetch()}
        empty={
          <p className="rounded-lg border border-line bg-surface p-4 text-ink-secondary">{t('sales.report.empty')}</p>
        }
      />
    </section>
  );
}

type Line = Schemas['PerformanceLineOut'];

function TargetDialog({ line, month, onClose }: { line: Line; month: string; onClose: () => void }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const current = Object.entries(line.target_minor)[0];
  const [currency, setCurrency] = useState(current?.[0] ?? 'EGP');
  const [amount, setAmount] = useState(current ? toMajor(current[1], current[0]) : '');
  const { failure, setFailure, capture } = useFailure();
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    const minor = toMinor(amount, currency);
    if (minor === null) {
      setFailure(t('crm.error.invalid_amount'));
      return;
    }
    try {
      await api.PUT('/api/v1/sales/targets', {
        body: {
          month,
          unit_id: line.subject?.id ?? null,
          amount_minor: amount.trim() === '' ? null : minor,
          currency,
        },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      capture(error);
    }
  };
  const name = line.subject ? unitName(line.subject, locale) : '';
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('sales.target.title', { name })}>
      <form noValidate onSubmit={(e) => void save(e)} className="flex flex-col gap-4">
        {failure ? (
          <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex gap-3">
          <TextField
            id="target-amount"
            className="flex-1"
            label={t('sales.target.amount')}
            hint={t('sales.target.hint')}
            inputMode="decimal"
            dir="ltr"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          <TextField
            id="target-currency"
            className="w-28"
            label={t('opportunity.field.currency')}
            dir="ltr"
            maxLength={3}
            value={currency}
            onChange={(e) => setCurrency(e.target.value.toUpperCase())}
          />
        </div>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary">
            {t('client.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Performance() {
  const { t, locale, money, number } = useI18n();
  const { can } = useAuth();
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [editing, setEditing] = useState<Line | null>(null);
  const report = $api.useQuery('get', '/api/v1/sales/reports/performance', {
    params: { query: { month, by: 'unit' } },
  });
  const amounts = (values: Record<string, number>) =>
    Object.entries(values).map(([currency, value]) => (
      <span key={currency} className="block ns-tabular">
        {money(value, currency)}
      </span>
    ));
  const columns = useMemo<GridColumn<Line>[]>(
    () => [
      {
        id: 'team',
        header: t('sales.report.team'),
        cell: (r) => (r.subject ? <bdi>{unitName(r.subject, locale)}</bdi> : t('sales.report.unassigned')),
      },
      {
        id: 'won',
        header: t('sales.perf.won'),
        align: 'end',
        cell: (r) => (
          <>
            {amounts(r.won_minor)}
            <span className="text-sm text-ink-muted">{t('sales.perf.deals', { count: r.won_count })}</span>
          </>
        ),
      },
      {
        id: 'lost',
        header: t('sales.perf.lost'),
        align: 'end',
        cell: (r) => <span className="ns-tabular">{number(r.lost_count)}</span>,
      },
      {
        id: 'pipeline',
        header: t('sales.perf.pipeline'),
        align: 'end',
        cell: (r) => <>{amounts(r.pipeline_weighted_minor)}</>,
      },
      {
        id: 'target',
        header: t('sales.perf.target'),
        align: 'end',
        cell: (r) => {
          const entries = Object.entries(r.target_minor);
          return (
            <span className="inline-flex items-center gap-2">
              <span>
                {entries.map(([currency, value]) => {
                  const won = r.won_minor[currency] ?? 0;
                  return (
                    <span key={currency} className="block ns-tabular">
                      {money(value, currency)} ·{' '}
                      {number(value ? won / value : 0, { style: 'percent', maximumFractionDigits: 0 })}
                    </span>
                  );
                })}
              </span>
              {can('sales.targets:manage') && r.subject ? (
                <Button
                  compact
                  variant="ghost"
                  aria-label={t('sales.target.title', { name: unitName(r.subject, locale) })}
                  onClick={() => setEditing(r)}
                >
                  <Icon name="edit" />
                </Button>
              ) : null}
            </span>
          );
        },
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps -- amounts is derived from money
    [t, locale, money, number, can],
  );
  return (
    <section aria-labelledby="sales-performance" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="sales-performance" className="text-heading-sm font-semibold">
          {t('sales.perf.title')}
        </h2>
        <TextField
          id="sales-month"
          type="month"
          label={t('sales.perf.month')}
          className="w-44"
          value={month}
          onChange={(e) => setMonth(e.target.value)}
        />
      </div>
      <p className="text-sm text-ink-secondary">{t('sales.perf.hint')}</p>
      <DataGrid
        label={t('sales.perf.title')}
        columns={columns}
        rows={report.data}
        getRowId={(r) => r.subject?.id ?? 'unassigned'}
        status={report.isPending ? 'loading' : report.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(report.error, t('state.error.title')) }}
        onRetry={() => void report.refetch()}
        empty={
          <p className="rounded-lg border border-line bg-surface p-4 text-ink-secondary">{t('sales.perf.empty')}</p>
        }
      />
      {editing ? <TargetDialog line={editing} month={month} onClose={() => setEditing(null)} /> : null}
    </section>
  );
}

export function SalesPage() {
  const { t } = useI18n();
  const { can, state } = useAuth();
  const me = state.status === 'signed-in' ? state.me.membership?.id : undefined;
  const units = $api.useQuery('get', '/api/v1/org/units');
  const [action, setAction] = useState<Action | null>(null);
  const list = units.data ?? [];
  const hasSales = list.some((u) => u.function === 'sales');
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('sales.title')}</h1>
      <div className="flex flex-col gap-8">
        {can('sales.reports:read') ? <Performance /> : null}
        {can('sales.reports:read') ? <Report /> : null}
        <section aria-labelledby="sales-structure" className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="sales-structure" className="text-heading-sm font-semibold">
              {t('sales.structure.title')}
            </h2>
            {can('sales.structure:manage') && !hasSales ? (
              <Button variant="primary" onClick={() => setAction({ type: 'create', parent: null })}>
                <Icon name="plus" />
                {t('sales.action.addDepartment')}
              </Button>
            ) : null}
          </div>
          <div className="rounded-lg border border-line bg-surface px-4">
            {units.isPending ? (
              <LoadingState />
            ) : list.length === 0 ? (
              <EmptyState title={t('sales.structure.empty.title')} body={t('sales.structure.empty.body')} />
            ) : (
              <ul aria-labelledby="sales-structure" className="divide-y divide-line">
                {list.map((u) => (
                  <UnitRow key={u.id} unit={u} me={me} onAction={setAction} />
                ))}
              </ul>
            )}
          </div>
        </section>
      </div>
      {action ? <Actions action={action} units={list} onClose={() => setAction(null)} /> : null}
    </>
  );
}
