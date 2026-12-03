/**
 * Sales organization (ADR-0029): performance, the clients-by-team report and the sales structure (the shared
 * structure section, limited to sales units).
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, DataGrid, Dialog, Icon, TextField, type GridColumn } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { StructureSection, unitName, useFailure } from '../org/structure';
import { toMajor, toMinor } from '../pipeline/shared';

type Counts = Schemas['UnitCountsOut'];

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
  const { can } = useAuth();
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('sales.title')}</h1>
      <div className="flex flex-col gap-8">
        {can('sales.reports:read') ? <Performance /> : null}
        {can('sales.reports:read') ? <Report /> : null}
        <StructureSection scope="sales" headingId="sales-structure" />
      </div>
    </>
  );
}
