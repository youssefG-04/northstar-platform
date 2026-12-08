/**
 * Insights (S1.10, FR-ANA-01..03): profitability, budget and retainer burn, utilization. Every figure is a value or
 * "unavailable" with its reason, never an invented zero (L-15, N-17); the client's media budget is shown apart from
 * revenue (L-16). Cost and margin need the COST class: without it they show as restricted.
 */
import { $api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  AllowanceMeter,
  DataGrid,
  EmptyState,
  ErrorState,
  KpiTile,
  LoadingState,
  SelectField,
  TextField,
  type GridColumn,
  type KpiState,
} from '@northstar/ui';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useMemo, useState, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';

type FigureOut = Schemas['FigureOut'];
type ProfitLine = Schemas['ProfitLineOut'];
type UtilizationLine = Schemas['UtilizationLineOut'];
type Burn = Schemas['BurnOut'];
export type InsightsView = 'profitability' | 'burn' | 'utilization';

const VIEWS: { view: InsightsView; label: MessageKey; permissions: string[] }[] = [
  { view: 'profitability', label: 'insights.tab.profitability', permissions: ['finance.cost:read'] },
  { view: 'burn', label: 'insights.tab.burn', permissions: ['delivery.projects:read', 'commercial.contracts:read'] },
  { view: 'utilization', label: 'insights.tab.utilization', permissions: ['resourcing.schedule:read'] },
];

type ProfitBy = 'client' | 'agreement' | 'project';
const HEADER: Record<ProfitBy, MessageKey> = {
  client: 'insights.client',
  agreement: 'insights.agreement',
  project: 'insights.project',
};
const COST_COLUMNS = new Set(['cost', 'margin', 'margin_pct']);
/** The line without a client, agreement or project of its own. */
const UNNAMED: Record<ProfitBy, MessageKey> = {
  client: 'insights.internal',
  agreement: 'insights.noAgreement',
  project: 'insights.acrossProjects',
};

function thisMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

type MaybeFigure = FigureOut | null | undefined;

/** Text for figures: the value, or why it is unavailable. Tiles have room for the reason; a grid row gives it once,
 * under the row's name, and its cells only say "unavailable", so the numbers stay in narrow columns. */
function useFigures() {
  const { t, money, number } = useI18n();
  return useMemo(() => {
    const reasons = (figures: MaybeFigure[]) =>
      [...new Set(figures.flatMap((f) => (f && f.value == null ? f.reasons : [])))]
        .map((r) => t(`insights.reason.${r}` as MessageKey))
        .join(' · ');
    const unavailable = (f: FigureOut): KpiState => ({
      kind: 'unavailable',
      reason: [t('insights.unavailable'), reasons([f])].filter(Boolean).join(': '),
    });
    const restricted: KpiState = { kind: 'restricted', reason: t('insights.restricted') };
    const percent = (value: number) => number(value / 10000, { style: 'percent', maximumFractionDigits: 1 });
    return {
      /** For a tile: whole pounds, compact from a million up; the exact amount on hover. */
      money: (f: MaybeFigure): KpiState => {
        if (f == null) return restricted;
        if (f.value == null) return unavailable(f);
        const pounds = f.value / 100;
        const short = number(pounds, {
          style: 'currency',
          currency: 'EGP',
          maximumFractionDigits: Math.abs(pounds) >= 1_000_000 ? 1 : 0,
          notation: Math.abs(pounds) >= 1_000_000 ? 'compact' : 'standard',
        });
        return { kind: 'value', value: short, full: money(f.value, 'EGP') };
      },
      percent: (f: MaybeFigure): KpiState =>
        f == null ? restricted : f.value == null ? unavailable(f) : { kind: 'value', value: percent(f.value) },
      /** For a grid cell. */
      cell: (f: FigureOut, format: 'money' | 'percent') =>
        f.value == null ? (
          <span className="text-sm text-ink-secondary">{t('insights.unavailable')}</span>
        ) : (
          <span className="ns-tabular">{format === 'money' ? money(f.value, 'EGP') : percent(f.value)}</span>
        ),
      /** Under a row's name: why its unavailable figures are unavailable. */
      why: (figures: MaybeFigure[]) => {
        const text = reasons(figures);
        return text ? `${t('insights.unavailable')}: ${text}` : '';
      },
      hours: (minutes: number) => number(minutes / 60, { maximumFractionDigits: 1 }),
    };
  }, [t, money, number]);
}

/** A row's name, and why any of its figures is unavailable. */
function RowName({ children, why }: { children: ReactNode; why: string }) {
  return (
    <div className="flex min-w-48 max-w-72 flex-col gap-0.5 whitespace-normal">
      {children}
      {why ? <span className="text-sm text-ink-secondary">{why}</span> : null}
    </div>
  );
}

function Profitability() {
  const { t, locale, date } = useI18n();
  const f = useFigures();
  const [from, setFrom] = useState(thisMonth);
  const [to, setTo] = useState(thisMonth);
  const [by, setBy] = useState<ProfitBy>('client');
  const report = $api.useQuery('get', '/api/v1/analytics/profitability', {
    params: { query: { from, to: to < from ? from : to, by } },
  });
  const costVisible = report.data?.cost_visible ?? false;
  const columns = useMemo<GridColumn<ProfitLine>[]>(() => {
    const name = (r: ProfitLine) => {
      const text = locale === 'ar' && r.name_ar ? r.name_ar : r.name;
      if (!r.id) return t(UNNAMED[by]);
      const label = <bdi>{r.number ? `${r.number} · ${text}` : text}</bdi>;
      const link = 'font-medium text-brand-text';
      if (by === 'agreement')
        return (
          <Link to="/agreements/$agreementId" params={{ agreementId: r.id }} className={link}>
            {label}
          </Link>
        );
      return by === 'project' ? (
        <Link to="/projects/$projectId" params={{ projectId: r.id }} className={link}>
          {label}
        </Link>
      ) : (
        <Link to="/clients/$companyId" params={{ companyId: r.id }} className={link}>
          {label}
        </Link>
      );
    };
    const all: GridColumn<ProfitLine>[] = [
      {
        id: 'name',
        header: t(HEADER[by]),
        cell: (r) => <RowName why={f.why([r.revenue, r.cost, r.margin, r.margin_bp, r.media])}>{name(r)}</RowName>,
      },
      { id: 'hours', header: t('insights.hours'), align: 'end', cell: (r) => f.hours(r.approved_minutes) },
      { id: 'revenue', header: t('insights.revenue'), align: 'end', cell: (r) => f.cell(r.revenue, 'money') },
      {
        id: 'cost',
        header: t('insights.cost'),
        align: 'end',
        cell: (r) => (r.cost ? f.cell(r.cost, 'money') : null),
      },
      {
        id: 'margin',
        header: t('insights.margin'),
        align: 'end',
        cell: (r) => (r.margin ? f.cell(r.margin, 'money') : null),
      },
      {
        id: 'margin_pct',
        header: t('insights.marginPercent'),
        align: 'end',
        cell: (r) => (r.margin_bp ? f.cell(r.margin_bp, 'percent') : null),
      },
      { id: 'media', header: t('insights.media'), align: 'end', cell: (r) => f.cell(r.media, 'money') },
    ];
    // Without COST, cost and margin are left out of the grid; the tiles say they are restricted.
    return all.filter((c) => costVisible || !COST_COLUMNS.has(c.id));
  }, [t, locale, by, f, costVisible]);
  const total = report.data?.total;
  return (
    <section aria-labelledby="insights-profitability" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="insights-profitability" className="text-heading-sm font-semibold">
          {t('insights.tab.profitability')}
        </h2>
        <div className="flex flex-wrap items-end gap-3">
          <TextField
            id="profit-from"
            type="month"
            label={t('insights.from')}
            className="w-44"
            value={from}
            onChange={(e) => setFrom(e.target.value || thisMonth())}
          />
          <TextField
            id="profit-to"
            type="month"
            label={t('insights.to')}
            className="w-44"
            value={to}
            onChange={(e) => setTo(e.target.value || thisMonth())}
          />
          <SelectField
            id="profit-by"
            label={t('insights.by')}
            value={by}
            onChange={(e) => setBy(e.target.value as ProfitBy)}
            options={[
              { value: 'client', label: t('insights.byClient') },
              { value: 'agreement', label: t('insights.byAgreement') },
              { value: 'project', label: t('insights.byProject') },
            ]}
          />
        </div>
      </div>
      <p className="text-sm text-ink-secondary">{t('insights.profitHint')}</p>
      {total ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <KpiTile label={t('insights.revenue')} state={f.money(total.revenue)} />
          <KpiTile label={t('insights.cost')} state={f.money(total.cost)} />
          <KpiTile label={t('insights.margin')} state={f.money(total.margin)} />
          <KpiTile label={t('insights.marginPercent')} state={f.percent(total.margin_bp)} />
          <KpiTile label={t('insights.media')} state={f.money(total.media)} />
        </div>
      ) : null}
      <DataGrid
        label={t('insights.tab.profitability')}
        columns={columns}
        rows={report.data?.lines}
        getRowId={(r) => r.id ?? 'internal'}
        status={report.isPending ? 'loading' : report.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(report.error, t('state.error.title')) }}
        onRetry={() => void report.refetch()}
        empty={<EmptyState title={t('insights.empty.title')} body={t('insights.empty.profit')} />}
      />
      {report.data ? (
        <p className="text-sm text-ink-muted">
          {t('insights.updated', { time: date(report.data.refreshed_at, { dateStyle: 'medium', timeStyle: 'short' }) })}
        </p>
      ) : null}
    </section>
  );
}

function BurnList({ kind }: { kind: 'project' | 'retainer' }) {
  const { t, number } = useI18n();
  const burns = $api.useQuery('get', '/api/v1/analytics/burn', { params: { query: { kind } } });
  const hours = (minutes: number) => number(minutes / 60, { maximumFractionDigits: 1 });
  const title = kind === 'project' ? t('insights.burn.projects') : t('insights.burn.retainers');
  const headingId = `insights-burn-${kind}`;
  if (burns.isPending) return <LoadingState label={title} />;
  if (burns.isError)
    return (
      <ErrorState message={problemMessage(burns.error, t('state.error.title'))} onRetry={() => void burns.refetch()} />
    );
  return (
    <section aria-labelledby={headingId} className="flex flex-col gap-3">
      <h2 id={headingId} className="text-heading-sm font-semibold">
        {title}
      </h2>
      {burns.data.length ? (
        <ul className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-4">
          {burns.data.map((b: Burn) => {
            const percent =
              b.burn_bp.value == null
                ? ''
                : ` · ${number(b.burn_bp.value / 10000, { style: 'percent', maximumFractionDigits: 0 })}`;
            const name = b.number ? `${b.number} · ${b.name}` : b.name;
            return (
              <li key={`${b.kind}-${b.id}`}>
                <AllowanceMeter
                  label={name}
                  used={b.used_minutes}
                  total={b.budget_minutes}
                  summary={
                    t('insights.burn.summary', { used: hours(b.used_minutes), total: hours(b.budget_minutes) }) +
                    percent
                  }
                  states={{ warning: t('insights.burn.warning'), danger: t('insights.burn.danger') }}
                  over={
                    b.used_minutes > b.budget_minutes
                      ? t('insights.burn.over', { hours: hours(b.used_minutes - b.budget_minutes) })
                      : undefined
                  }
                />
                <Link
                  {...(b.kind === 'project'
                    ? { to: '/projects/$projectId', params: { projectId: b.id } }
                    : { to: '/agreements/$agreementId', params: { agreementId: b.id } })}
                  className="text-sm text-brand-text"
                >
                  {t('insights.burn.open', { name })}
                </Link>
              </li>
            );
          })}
        </ul>
      ) : (
        <p className="rounded-lg border border-line bg-surface p-4 text-ink-secondary">
          {kind === 'project' ? t('insights.burn.noProjects') : t('insights.burn.noRetainers')}
        </p>
      )}
    </section>
  );
}

function BurnView() {
  const { can } = useAuth();
  return (
    <div className="flex flex-col gap-6">
      {can('delivery.projects:read') ? <BurnList kind="project" /> : null}
      {can('commercial.contracts:read') ? <BurnList kind="retainer" /> : null}
    </div>
  );
}

function monthStart(): string {
  return `${thisMonth()}-01`;
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

function Utilization() {
  const { t, locale, date } = useI18n();
  const f = useFigures();
  const [from, setFrom] = useState(monthStart);
  const [to, setTo] = useState(today);
  const [by, setBy] = useState<'person' | 'unit'>('person');
  const report = $api.useQuery('get', '/api/v1/analytics/utilization', {
    params: { query: { from, to: to < from ? from : to, by } },
  });
  const columns = useMemo<GridColumn<UtilizationLine>[]>(
    () => [
      {
        id: 'name',
        header: by === 'person' ? t('insights.person') : t('insights.unit'),
        cell: (r) => (
          <RowName why={f.why([r.utilization_bp])}>
            <bdi>{r.id ? (locale === 'ar' && r.name_ar ? r.name_ar : r.name) : t('insights.noUnit')}</bdi>
          </RowName>
        ),
      },
      { id: 'capacity', header: t('insights.capacity'), align: 'end', cell: (r) => f.hours(r.capacity_minutes) },
      { id: 'leave', header: t('insights.leave'), align: 'end', cell: (r) => f.hours(r.leave_minutes) },
      { id: 'logged', header: t('insights.logged'), align: 'end', cell: (r) => f.hours(r.logged_minutes) },
      { id: 'billable', header: t('insights.billable'), align: 'end', cell: (r) => f.hours(r.billable_minutes) },
      { id: 'booked', header: t('insights.booked'), align: 'end', cell: (r) => f.hours(r.booked_minutes) },
      {
        id: 'utilization',
        header: t('insights.utilization'),
        align: 'end',
        cell: (r) => f.cell(r.utilization_bp, 'percent'),
      },
    ],
    [t, locale, by, f],
  );
  const total = report.data?.total;
  return (
    <section aria-labelledby="insights-utilization" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="insights-utilization" className="text-heading-sm font-semibold">
          {t('insights.tab.utilization')}
        </h2>
        <div className="flex flex-wrap items-end gap-3">
          <TextField
            id="util-from"
            type="date"
            label={t('insights.from')}
            className="w-44"
            value={from}
            onChange={(e) => setFrom(e.target.value || monthStart())}
          />
          <TextField
            id="util-to"
            type="date"
            label={t('insights.to')}
            className="w-44"
            value={to}
            onChange={(e) => setTo(e.target.value || today())}
          />
          <SelectField
            id="util-by"
            label={t('insights.by')}
            value={by}
            onChange={(e) => setBy(e.target.value as 'person' | 'unit')}
            options={[
              { value: 'person', label: t('insights.byPerson') },
              { value: 'unit', label: t('insights.byUnit') },
            ]}
          />
        </div>
      </div>
      <p className="text-sm text-ink-secondary">{t('insights.utilizationHint')}</p>
      {report.data?.weeks.length ? (
        <p className="text-sm text-ink-secondary">
          {t('insights.weeksCounted', {
            count: report.data.weeks.length,
            first: date(report.data.weeks[0] ?? '', { dateStyle: 'medium' }),
          })}
        </p>
      ) : null}
      {total ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <KpiTile label={t('insights.utilization')} state={f.percent(total.utilization_bp)} />
          <KpiTile label={t('insights.billable')} state={{ kind: 'value', value: f.hours(total.billable_minutes) }} />
          <KpiTile label={t('insights.capacity')} state={{ kind: 'value', value: f.hours(total.capacity_minutes) }} />
          <KpiTile label={t('insights.leave')} state={{ kind: 'value', value: f.hours(total.leave_minutes) }} />
        </div>
      ) : null}
      <DataGrid
        label={t('insights.tab.utilization')}
        columns={columns}
        rows={report.data?.lines}
        getRowId={(r) => r.id ?? 'none'}
        status={report.isPending ? 'loading' : report.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(report.error, t('state.error.title')) }}
        onRetry={() => void report.refetch()}
        empty={<EmptyState title={t('insights.empty.title')} body={t('insights.empty.utilization')} />}
      />
    </section>
  );
}

export function InsightsPage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const search: { view?: InsightsView } = useSearch({ strict: false });
  const allowed = VIEWS.filter((v) => v.permissions.some((p) => can(p)));
  const current = allowed.find((v) => v.view === search.view) ?? allowed[0];
  return (
    <>
      <h1 className="mb-2 text-heading-lg font-semibold">{t('insights.title')}</h1>
      <p className="mb-4 max-w-prose text-ink-secondary">{t('insights.help')}</p>
      <nav aria-label={t('insights.title')} className="mb-6 flex flex-wrap gap-2 border-b border-line">
        {allowed.map((v) => (
          <button
            key={v.view}
            type="button"
            aria-current={current?.view === v.view ? 'page' : undefined}
            onClick={() => void navigate({ to: '/insights', search: { view: v.view } })}
            className={
              current?.view === v.view
                ? '-mb-px border-b-2 border-brand px-3 py-2 font-medium text-brand-text'
                : 'px-3 py-2 text-ink-secondary hover:text-ink'
            }
          >
            {t(v.label)}
          </button>
        ))}
      </nav>
      {current?.view === 'profitability' ? <Profitability /> : null}
      {current?.view === 'burn' ? <BurnView /> : null}
      {current?.view === 'utilization' ? <Utilization /> : null}
    </>
  );
}
