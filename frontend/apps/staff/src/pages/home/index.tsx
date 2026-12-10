/**
 * Role homes (S1.10b, FR-ANA-05; SCREEN_SPECIFICATIONS S-03 owner, S-04 operations, S-05 account manager, S-07
 * project manager, S-06 sales, S-08 my work, S-09 finance, S-10 HR). One page for every home: the
 * server says which homes this person may open and fills the one chosen. Figures are for whole months compared with
 * the months before or a year earlier; figures of today say so. A figure is a value, "unavailable" with its reasons,
 * or restricted, never an invented zero (N-17). Every tile and attention item leads to the records behind it.
 */
import { $api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  AllowanceMeter,
  BarChart,
  Button,
  EmptyState,
  ErrorState,
  Icon,
  KpiTile,
  LoadingState,
  SelectField,
  type KpiState,
} from '@northstar/ui';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useMemo, type ReactNode } from 'react';

import { AskAiButton } from '../../app/ai';
import { problemMessage } from '../../app/forms';
import { useFigures, type MaybeFigure } from '../insights/figures';
import { HomePage as NoHome } from '../work';

type Home = Schemas['HomeOut'];
type Tile = Schemas['HomeTileOut'];
type RankLine = Schemas['HomeRankLineOut'];
type CapacityRow = Schemas['HomeCapacityRowOut'];
type BudgetLine = Schemas['HomeBudgetLineOut'];
type StageLine = Schemas['HomeStageOut'];
type AwayLine = Schemas['HomeAwayOut'];
type MyTask = Schemas['HomeTaskOut'];
type LeaveLeft = Schemas['HomeLeaveOut'];
export type HomeView = NonNullable<Home['view']>;
export const PERIODS = ['this_month', 'last_month', 'this_quarter', 'last_quarter', 'this_year'] as const;
export type Period = (typeof PERIODS)[number];
export const COMPARES = ['previous', 'year', 'none'] as const;
export type Compare = (typeof COMPARES)[number];
export interface HomeSearch {
  view?: HomeView;
  period?: Period;
  compare?: Compare;
}

const TAB: Partial<Record<HomeView, MessageKey>> = {
  owner: 'home.tab.owner',
  finance: 'home.tab.finance',
  operations: 'home.tab.operations',
  project: 'home.tab.project',
  account: 'home.tab.account',
  sales: 'home.tab.sales',
  people: 'home.tab.people',
  member: 'home.tab.member',
};
const HEADING: Partial<Record<HomeView, MessageKey>> = {
  owner: 'home.heading.owner',
  finance: 'home.heading.finance',
  operations: 'home.heading.operations',
  project: 'home.heading.project',
  account: 'home.heading.account',
  sales: 'home.heading.sales',
  people: 'home.heading.people',
  member: 'home.heading.member',
};
const PERIOD_LABEL: Record<Period, MessageKey> = {
  this_month: 'home.period.this_month',
  last_month: 'home.period.last_month',
  this_quarter: 'home.period.this_quarter',
  last_quarter: 'home.period.last_quarter',
  this_year: 'home.period.this_year',
};
const COMPARE_LABEL: Record<Compare, MessageKey> = {
  previous: 'home.compare.previous',
  year: 'home.compare.year',
  none: 'home.compare.none',
};
const AGAINST: Record<'previous' | 'year', MessageKey> = {
  previous: 'home.against.previous',
  year: 'home.against.year',
};
const TILE_LABEL: Record<string, MessageKey> = {
  revenue: 'home.tile.revenue',
  margin: 'home.tile.margin',
  cash_collected: 'home.tile.cash_collected',
  overdue: 'home.tile.overdue',
  receivables: 'home.tile.receivables',
  utilization: 'home.tile.utilization',
  pipeline: 'home.tile.pipeline',
  timesheets_last_week: 'home.tile.timesheets_last_week',
  capacity_booked: 'home.tile.capacity_booked',
  tasks_overdue: 'home.tile.tasks_overdue',
  in_review: 'home.tile.in_review',
  won: 'home.tile.won',
  win_rate: 'home.tile.win_rate',
  target: 'home.tile.target',
  headcount: 'home.tile.headcount',
  on_leave_today: 'home.tile.on_leave_today',
  leave_pending: 'home.tile.leave_pending',
  my_overdue: 'home.tile.my_overdue',
  my_week: 'home.tile.my_week',
  my_booked: 'home.tile.my_booked',
};
const ATTENTION_LABEL: Record<string, MessageKey> = {
  approvals: 'home.attention.approvals',
  retainers_over: 'home.attention.retainers_over',
  projects_over: 'home.attention.projects_over',
  einvoices_rejected: 'home.attention.einvoices_rejected',
  clients_overdue: 'home.attention.clients_overdue',
  timesheets_waiting: 'home.attention.timesheets_waiting',
  expenses_waiting: 'home.attention.expenses_waiting',
  over_allocated: 'home.attention.over_allocated',
  tasks_overdue: 'home.attention.tasks_overdue',
  client_reviews: 'home.attention.client_reviews',
  deals_past_close: 'home.attention.deals_past_close',
  activities_overdue: 'home.attention.activities_overdue',
  my_timesheet: 'home.attention.my_timesheet',
};
const AGEING_LABEL: MessageKey[] = [
  'billing.owed.notDue',
  'billing.owed.days30',
  'billing.owed.days60',
  'billing.owed.days90',
  'billing.owed.older',
];
/** Figures where more is worse. */
const WORSE_WHEN_UP = new Set(['overdue', 'receivables']);
const CHART_LINES = 12;

/** Where the records behind a tile or an attention item are. */
function Destination({ item, children, label }: { item: string; children: ReactNode; label?: string }) {
  const className = 'font-medium text-brand-text';
  const props = { className, 'aria-label': label };
  switch (item) {
    case 'revenue':
    case 'margin':
      return (
        <Link to="/insights" search={{ view: 'profitability' }} {...props}>
          {children}
        </Link>
      );
    case 'utilization':
      return (
        <Link to="/insights" search={{ view: 'utilization' }} {...props}>
          {children}
        </Link>
      );
    case 'retainers_over':
    case 'projects_over':
      return (
        <Link to="/insights" search={{ view: 'burn' }} {...props}>
          {children}
        </Link>
      );
    case 'cash_collected':
    case 'overdue':
    case 'receivables':
    case 'clients_overdue':
      return (
        <Link to="/payments" {...props}>
          {children}
        </Link>
      );
    case 'pipeline':
      return (
        <Link to="/pipeline" {...props}>
          {children}
        </Link>
      );
    case 'einvoices_rejected':
      return (
        <Link to="/invoices" {...props}>
          {children}
        </Link>
      );
    case 'won':
    case 'win_rate':
    case 'target':
      return (
        <Link to="/sales" {...props}>
          {children}
        </Link>
      );
    case 'deals_past_close':
    case 'activities_overdue':
      return (
        <Link to="/pipeline" {...props}>
          {children}
        </Link>
      );
    case 'headcount':
      return (
        <Link to="/people" {...props}>
          {children}
        </Link>
      );
    case 'on_leave_today':
    case 'leave_pending':
      return (
        <Link to="/leave" {...props}>
          {children}
        </Link>
      );
    case 'my_timesheet':
      return (
        <Link to="/time" {...props}>
          {children}
        </Link>
      );
    case 'capacity_booked':
    case 'my_booked':
    case 'over_allocated':
      return (
        <Link to="/schedule" {...props}>
          {children}
        </Link>
      );
    case 'tasks_overdue':
    case 'in_review':
    case 'my_overdue':
    case 'my_week':
      return (
        <Link to="/tasks" {...props}>
          {children}
        </Link>
      );
    case 'client_reviews':
      return (
        <Link to="/projects" {...props}>
          {children}
        </Link>
      );
    case 'expenses_waiting':
      return (
        <Link to="/expenses" {...props}>
          {children}
        </Link>
      );
    default: // approvals, timesheets
      return (
        <Link to="/approvals" {...props}>
          {children}
        </Link>
      );
  }
}

/** The months of a period, counted from today in the browser's time zone. */
export function monthsOf(period: Period, today: Date): { from: string; to: string } {
  const month = (offset: number) => {
    const d = new Date(today.getFullYear(), today.getMonth() + offset, 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
  };
  const inQuarter = today.getMonth() % 3;
  switch (period) {
    case 'last_month':
      return { from: month(-1), to: month(-1) };
    case 'this_quarter':
      return { from: month(-inQuarter), to: month(2 - inQuarter) };
    case 'last_quarter':
      return { from: month(-inQuarter - 3), to: month(-inQuarter - 1) };
    case 'this_year':
      return { from: month(-today.getMonth()), to: month(0) };
    default:
      return { from: month(0), to: month(0) };
  }
}

function useTiles(compare: Compare) {
  const { t, number } = useI18n();
  const f = useFigures();
  return useMemo(() => {
    const restricted: KpiState = { kind: 'restricted', reason: t('home.restricted') };
    const state = (tile: Tile): KpiState =>
      tile.restricted
        ? restricted
        : tile.unit === 'percent'
          ? f.percent(tile.current)
          : tile.unit === 'count'
            ? f.count(tile.current)
            : f.money(tile.current);
    const delta = (tile: Tile): { text: string; tone: 'good' | 'bad' | 'neutral' } | undefined => {
      if (tile.restricted) return undefined;
      if (tile.key === 'pipeline' && tile.detail) {
        const total = f.money(tile.detail);
        return {
          text: total.kind === 'value' ? t('home.pipelineOf', { total: total.value }) : t('home.asOfToday'),
          tone: 'neutral',
        };
      }
      if (tile.as_of_today) return { text: t('home.asOfToday'), tone: 'neutral' };
      if (tile.key === 'timesheets_last_week') return { text: t('home.lastWeek'), tone: 'neutral' };
      if (compare === 'none' || !tile.previous || tile.current?.value == null) return undefined;
      const against = t(AGAINST[compare]);
      const before = tile.previous.value;
      const now = tile.current.value;
      if (before == null) return { text: t('home.delta.unavailable', { against }), tone: 'neutral' };
      if (now === before) return { text: t('home.delta.same', { against }), tone: 'neutral' };
      if (before === 0 && tile.unit === 'money')
        return { text: t('home.delta.fromNone', { against }), tone: 'neutral' };
      const change =
        tile.unit === 'percent'
          ? t('home.points', { value: number(Math.abs(now - before) / 100, { maximumFractionDigits: 1 }) })
          : number(Math.abs(now - before) / Math.abs(before), { style: 'percent', maximumFractionDigits: 0 });
      const up = now > before;
      const good = up !== WORSE_WHEN_UP.has(tile.key);
      return { text: t(up ? 'home.delta.up' : 'home.delta.down', { change, against }), tone: good ? 'good' : 'bad' };
    };
    return { state, delta };
  }, [t, number, f, compare]);
}

function Tiles({ home, compare }: { home: Home; compare: Compare }) {
  const { t } = useI18n();
  const tiles = useTiles(compare);
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
      {home.tiles.map((tile) => {
        const label = t(TILE_LABEL[tile.key] ?? 'home.drill');
        return (
          <KpiTile
            key={tile.key}
            label={label}
            state={tiles.state(tile)}
            delta={tiles.delta(tile)}
            action={
              tile.restricted ? undefined : (
                <Destination item={tile.key} label={t('home.drillTo', { label })}>
                  {t('home.drill')}
                </Destination>
              )
            }
          />
        );
      })}
    </div>
  );
}

function Attention({ home }: { home: Home }) {
  const { t } = useI18n();
  return (
    <section aria-labelledby="home-attention" className="rounded-lg border border-line bg-surface p-4">
      <h2 id="home-attention" className="mb-3 text-heading-sm font-semibold">
        {t('home.attention')}
      </h2>
      {home.attention.length ? (
        <ul className="flex flex-col gap-2">
          {home.attention.map((a) => (
            <li key={a.key} className="flex items-start gap-2">
              <Icon name="alert" size={16} className="mt-1 shrink-0 text-warning" />
              <Destination item={a.key}>
                {t(ATTENTION_LABEL[a.key] ?? 'home.attention', { count: a.count })}
              </Destination>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-ink-secondary">{t('home.attention.none')}</p>
      )}
    </section>
  );
}

function Ranking({ lines, compare }: { lines: RankLine[]; compare: Compare }) {
  const { t, locale, number } = useI18n();
  const f = useFigures();
  const costVisible = lines.some((li) => li.margin_bp != null);
  const name = (li: RankLine) =>
    li.id ? (locale === 'ar' && li.name_ar ? li.name_ar : li.name) : t('insights.internal');
  const change = (li: RankLine) => {
    const now = li.margin_bp?.value;
    const before = li.previous_margin_bp?.value;
    if (compare === 'none' || now == null || before == null || now === before) return '—';
    const points = t('home.points', { value: number(Math.abs(now - before) / 100, { maximumFractionDigits: 1 }) });
    return `${now > before ? '↑' : '↓'} ${points}`;
  };
  // Lines whose figure is unavailable cannot be drawn: they are named below the chart, with why.
  const drawn = lines.filter((li) => (costVisible ? li.margin_bp?.value != null : li.revenue.value != null));
  const missing = lines.filter((li) => !drawn.includes(li));
  const title = t(costVisible ? 'home.ranking' : 'home.ranking.byRevenue');
  const data = drawn.slice(0, CHART_LINES).map((li) => ({
    key: li.id ?? 'internal',
    label: name(li),
    value: costVisible ? (li.margin_bp?.value ?? 0) / 100 : (li.revenue.value ?? 0) / 100,
    labelCell: li.id ? (
      <Link to="/clients/$companyId" params={{ companyId: li.id }} className="font-medium text-brand-text">
        <bdi>{name(li)}</bdi>
      </Link>
    ) : (
      name(li)
    ),
    cells: costVisible ? { revenue: f.cell(li.revenue, 'money'), change: change(li) } : {},
  }));
  return (
    <section aria-labelledby="home-ranking" className="flex flex-col gap-2">
      <h2 id="home-ranking" className="sr-only">
        {title}
      </h2>
      {!lines.length ? (
        <p className="rounded-lg border border-line bg-surface p-4 text-ink-secondary">{t('home.ranking.empty')}</p>
      ) : drawn.length ? (
        <BarChart
          title={drawn.length > CHART_LINES ? t('home.ranking.shown', { count: CHART_LINES }) : title}
          data={data}
          valueLabel={t(costVisible ? 'insights.marginPercent' : 'insights.revenue')}
          categoryLabel={t('insights.client')}
          format={(v) =>
            costVisible
              ? number(v / 100, { style: 'percent', maximumFractionDigits: 1 })
              : number(v, { style: 'currency', currency: 'EGP', maximumFractionDigits: 0 })
          }
          {...(costVisible
            ? {
                axisFormat: (v: number) => number(v / 100, { style: 'percent', maximumFractionDigits: 0 }),
                columns: [
                  { key: 'revenue', header: t('insights.revenue'), numeric: true },
                  { key: 'change', header: t('home.ranking.change'), numeric: true },
                ],
              }
            : {})}
        />
      ) : (
        <h3 className="text-heading-sm font-semibold">{title}</h3>
      )}
      {missing.length ? (
        <p className="text-sm text-ink-secondary">
          {t('home.ranking.noMargin', { reasons: f.reasons(missing.flatMap((li) => [li.revenue, li.margin_bp])) })}{' '}
          {missing.map((li, i) => (
            <span key={li.id ?? 'internal'}>
              {i ? ' · ' : null}
              {li.id ? (
                <Link to="/clients/$companyId" params={{ companyId: li.id }} className="font-medium text-brand-text">
                  <bdi>{name(li)}</bdi>
                </Link>
              ) : (
                name(li)
              )}
            </span>
          ))}
        </p>
      ) : null}
      {costVisible ? <p className="text-sm text-ink-secondary">{t('home.ranking.hint')}</p> : null}
      <Link to="/insights" search={{ view: 'profitability' }} className="text-sm font-medium text-brand-text">
        {t('home.ranking.all')}
      </Link>
    </section>
  );
}

function Capacity({ rows }: { rows: CapacityRow[] }) {
  const { t, locale, date, number } = useI18n();
  const weeks = rows[0]?.cells.map((c) => c.week_start) ?? [];
  const share = (part: number, whole: number) => number(part / whole, { style: 'percent', maximumFractionDigits: 0 });
  return (
    <section
      aria-labelledby="home-capacity"
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4"
    >
      <div>
        <h2 id="home-capacity" className="text-heading-sm font-semibold">
          {t('home.capacity')}
        </h2>
        <p className="max-w-prose text-sm text-ink-secondary">{t('home.capacity.hint')}</p>
      </div>
      {!rows.length ? (
        <p className="text-ink-secondary">{t('home.capacity.empty')}</p>
      ) : (
        // A scrolling region is focusable and named, so keyboard users can scroll it (WCAG 2.1.1).
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label={t('home.capacity')}>
          <table className="w-full min-w-[36rem] border-collapse text-sm">
            <caption className="sr-only">{t('home.capacity')}</caption>
            <thead>
              <tr>
                <th scope="col" className="p-2 text-start font-medium text-ink-secondary">
                  {t('home.capacity.team')}
                </th>
                {weeks.map((w) => (
                  <th key={w} scope="col" className="p-2 text-start font-medium text-ink-secondary">
                    {t('home.capacity.week', { date: date(w, { day: 'numeric', month: 'short' }) })}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.id ?? 'none'} className="border-t border-line">
                  <th scope="row" className="p-2 text-start font-medium">
                    <bdi>
                      {row.id ? (locale === 'ar' && row.name_ar ? row.name_ar : row.name) : t('home.capacity.noTeam')}
                    </bdi>
                    <span className="block text-xs font-normal text-ink-secondary">
                      {t('home.capacity.people', { count: row.people })}
                    </span>
                  </th>
                  {row.cells.map((c) => {
                    const over = c.capacity_minutes > 0 && c.confirmed_minutes > c.capacity_minutes;
                    const fill = c.capacity_minutes
                      ? Math.min(100, (100 * c.confirmed_minutes) / c.capacity_minutes)
                      : 0;
                    return (
                      <td key={c.week_start} className={`p-2 align-top ${over ? 'bg-danger-bg' : ''}`}>
                        {c.capacity_minutes ? (
                          <>
                            <span className="ns-tabular block">
                              {t('home.capacity.booked', { value: share(c.confirmed_minutes, c.capacity_minutes) })}
                            </span>
                            <span
                              aria-hidden
                              className="mt-1 block h-1.5 w-full overflow-hidden rounded-full bg-subtle"
                            >
                              <span
                                className={`block h-full ${over ? 'bg-danger-solid' : 'bg-success'}`}
                                style={{ inlineSize: `${fill}%` }}
                              />
                            </span>
                            {c.tentative_minutes ? (
                              <span className="ns-tabular block text-xs text-ink-secondary">
                                {t('home.capacity.tentative', {
                                  value: share(c.tentative_minutes, c.capacity_minutes),
                                })}
                              </span>
                            ) : null}
                            {over ? (
                              <span className="flex items-center gap-1 text-xs text-danger">
                                <Icon name="alert" size={12} />
                                {t('home.capacity.over')}
                              </span>
                            ) : null}
                          </>
                        ) : (
                          <span className="text-ink-secondary">{t('home.capacity.noCapacity')}</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function Budgets({ lines }: { lines: BudgetLine[] }) {
  const { t, number } = useI18n();
  const hours = (minutes: number) => number(minutes / 60, { maximumFractionDigits: 1 });
  return (
    <section
      aria-labelledby="home-budgets"
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4"
    >
      <h2 id="home-budgets" className="text-heading-sm font-semibold">
        {t('home.budgets')}
      </h2>
      {lines.length ? (
        <ul className="flex flex-col gap-4">
          {lines.map((b) => {
            const percent =
              b.burn_bp.value == null
                ? ''
                : ` · ${number(b.burn_bp.value / 10000, { style: 'percent', maximumFractionDigits: 0 })}`;
            const name = b.number ? `${b.number} · ${b.name}` : b.name;
            return (
              <li key={`${b.kind}-${b.id}`} className="flex flex-col gap-1">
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
        <p className="text-ink-secondary">{t('home.budgets.none')}</p>
      )}
      <Link to="/insights" search={{ view: 'burn' }} className="text-sm font-medium text-brand-text">
        {t('home.budgets.all')}
      </Link>
    </section>
  );
}

function Stages({ lines }: { lines: StageLine[] }) {
  const { t, locale, number } = useI18n();
  const f = useFigures();
  const why = f.why(lines.map((s) => s.weighted));
  const title = t('home.stages');
  const egp = (v: number) => number(v, { style: 'currency', currency: 'EGP', maximumFractionDigits: 0 });
  return (
    <section aria-labelledby="home-stages" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 id="home-stages" className={lines.length && !why ? 'sr-only' : 'text-heading-sm font-semibold'}>
        {title}
      </h2>
      {why ? (
        <p className="text-ink-secondary">{why}</p>
      ) : !lines.length ? (
        <p className="text-ink-secondary">{t('home.stages.empty')}</p>
      ) : (
        <BarChart
          title={title}
          data={lines.map((s) => ({
            key: s.id,
            label: locale === 'ar' && s.name_ar ? s.name_ar : s.name,
            value: (s.weighted.value ?? 0) / 100,
            cells: {
              count: number(s.count),
              value: s.value.value == null ? '—' : egp(s.value.value / 100),
            },
          }))}
          valueLabel={t('home.stages.weighted')}
          categoryLabel={t('home.stages.stage')}
          columns={[
            { key: 'count', header: t('home.stages.count'), numeric: true },
            { key: 'value', header: t('home.stages.value'), numeric: true },
          ]}
          format={egp}
        />
      )}
      <Link to="/pipeline" className="text-sm font-medium text-brand-text">
        {t('home.stages.all')}
      </Link>
    </section>
  );
}

function Away({ lines }: { lines: AwayLine[] }) {
  const { t, locale, date } = useI18n();
  const day = (iso: string) => date(iso, { weekday: 'short', day: 'numeric', month: 'short' });
  return (
    <section aria-labelledby="home-away" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 id="home-away" className="text-heading-sm font-semibold">
        {t('home.away')}
      </h2>
      {lines.length ? (
        <ul className="flex flex-col divide-y divide-line">
          {lines.map((a) => (
            <li key={`${a.membership_id}-${a.start_date}`} className="flex flex-wrap justify-between gap-2 py-2">
              <Link
                to="/people/$membershipId"
                params={{ membershipId: a.membership_id }}
                className="font-medium text-brand-text"
              >
                {a.name}
              </Link>
              <span className="text-sm text-ink-secondary">
                {(locale === 'ar' && a.type_name_ar ? a.type_name_ar : a.type_name) + ' · '}
                {a.start_date === a.end_date
                  ? day(a.start_date)
                  : t('home.range', { start: day(a.start_date), end: day(a.end_date) })}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-ink-secondary">{t('home.away.none')}</p>
      )}
      <Link to="/leave" className="text-sm font-medium text-brand-text">
        {t('home.away.all')}
      </Link>
    </section>
  );
}

const WHEN: MyTask['when'][] = ['overdue', 'today', 'week', 'later'];
const WHEN_LABEL: Record<MyTask['when'], MessageKey> = {
  overdue: 'home.tasks.overdue',
  today: 'home.tasks.today',
  week: 'home.tasks.week',
  later: 'home.tasks.later',
};

function MyTasks({ tasks }: { tasks: MyTask[] }) {
  const { t, date } = useI18n();
  return (
    <section aria-labelledby="home-tasks" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 id="home-tasks" className="text-heading-sm font-semibold">
        {t('home.tasks')}
      </h2>
      {tasks.length ? (
        WHEN.filter((w) => tasks.some((task) => task.when === w)).map((w) => (
          <div key={w} className="flex flex-col gap-1">
            <h3 className="text-sm font-semibold text-ink-secondary">{t(WHEN_LABEL[w])}</h3>
            <ul className="flex flex-col divide-y divide-line">
              {tasks
                .filter((task) => task.when === w)
                .map((task) => (
                  <li key={task.id} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-2">
                    <Link to="/tasks/$taskId" params={{ taskId: task.id }} className="font-medium text-brand-text">
                      {task.title}
                    </Link>
                    <span className="text-sm text-ink-secondary">
                      {[
                        task.project_name,
                        task.due_date
                          ? t('home.tasks.due', { date: date(task.due_date, { day: 'numeric', month: 'short' }) })
                          : '',
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </span>
                  </li>
                ))}
            </ul>
          </div>
        ))
      ) : (
        <p className="text-ink-secondary">{t('home.tasks.none')}</p>
      )}
      <Link to="/tasks" className="text-sm font-medium text-brand-text">
        {t('home.tasks.all')}
      </Link>
    </section>
  );
}

function MyLeave({ lines }: { lines: LeaveLeft[] }) {
  const { t, locale, number } = useI18n();
  return (
    <section aria-labelledby="home-leave" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 id="home-leave" className="text-heading-sm font-semibold">
        {t('home.leave')}
      </h2>
      {lines.length ? (
        <dl className="flex flex-col gap-2">
          {lines.map((li) => (
            <div key={li.leave_type_id} className="flex justify-between gap-2">
              <dt>{locale === 'ar' && li.name_ar ? li.name_ar : li.name}</dt>
              <dd className="ns-tabular text-ink-secondary">
                {t('home.leave.left', {
                  available: number(Number(li.available), { maximumFractionDigits: 1 }),
                  granted: number(Number(li.granted), { maximumFractionDigits: 1 }),
                })}
              </dd>
            </div>
          ))}
        </dl>
      ) : (
        <p className="text-ink-secondary">{t('home.leave.none')}</p>
      )}
      <Link to="/leave" className="text-sm font-medium text-brand-text">
        {t('home.leave.request')}
      </Link>
    </section>
  );
}

function Ageing({ buckets }: { buckets: MaybeFigure[] }) {
  const { t, number } = useI18n();
  const f = useFigures();
  const why = f.why(buckets);
  const owed = buckets.some((b) => (b?.value ?? 0) > 0);
  // The chart names itself (its caption); the heading is then for assistive technology only, never shown twice.
  const charted = !why && owed;
  return (
    <section aria-labelledby="home-ageing" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <h2 id="home-ageing" className={charted ? 'sr-only' : 'text-heading-sm font-semibold'}>
        {t('home.ageing')}
      </h2>
      {why ? (
        <p className="text-ink-secondary">{why}</p>
      ) : !owed ? (
        <p className="text-ink-secondary">{t('billing.owed.empty')}</p>
      ) : (
        <BarChart
          title={t('home.ageing')}
          data={buckets.map((b, i) => ({
            key: String(i),
            label: t(AGEING_LABEL[i] ?? 'billing.owed.older'),
            value: (b?.value ?? 0) / 100,
          }))}
          valueLabel={t('home.ageing.amount')}
          format={(v) => number(v, { style: 'currency', currency: 'EGP', maximumFractionDigits: 0 })}
        />
      )}
      <Link to="/payments" className="text-sm font-medium text-brand-text">
        {t('billing.owed.title')}
      </Link>
    </section>
  );
}

/** "Good morning, Karim" (S-03 header), by the hour of the person's own clock. */
function Greeting() {
  const { t } = useI18n();
  const { state } = useAuth();
  const name = state.status === 'signed-in' ? state.me.identity.name.trim().split(/\s+/)[0] : '';
  const hour = new Date().getHours();
  const key = hour < 12 ? 'home.greeting.morning' : hour < 18 ? 'home.greeting.afternoon' : 'home.greeting.evening';
  return (
    <p dir="auto" className="text-ink-secondary">
      {t(key, { name: name || 'none' })}
    </p>
  );
}

/** While the organization's setup is unfinished, whoever manages its settings is shown the way back to it (S-02). */
function SetupCard() {
  const { t, number } = useI18n();
  const { can } = useAuth();
  const allowed = can('org.settings:manage');
  const query = $api.useQuery('get', '/api/v1/onboarding', {}, { enabled: allowed });
  if (!allowed || !query.data || query.data.finished_at) return null;
  const steps = Object.values(query.data.steps);
  const done = steps.filter((s) => s !== 'open').length;
  return (
    <section
      aria-labelledby="home-setup"
      className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-surface p-4"
    >
      <div className="flex flex-col gap-1">
        <h2 id="home-setup" className="text-heading-sm font-semibold">
          {t('home.setup.title')}
        </h2>
        <p className="text-ink-secondary">
          {t('home.setup.progress', { done: number(done), total: number(steps.length) })}
        </p>
      </div>
      <Button asChild variant="primary">
        <Link to="/onboarding">{t('home.setup.continue')}</Link>
      </Button>
    </section>
  );
}

export function RoleHomePage() {
  const { t, date } = useI18n();
  const navigate = useNavigate();
  const search: HomeSearch = useSearch({ strict: false });
  const period = search.period ?? 'this_month';
  const compare = search.compare ?? 'previous';
  const months = useMemo(() => monthsOf(period, new Date()), [period]);
  const query = $api.useQuery('get', '/api/v1/home', {
    params: { query: { from: months.from, to: months.to, compare, ...(search.view ? { view: search.view } : {}) } },
  });
  const go = (next: HomeSearch) => void navigate({ to: '/', search: { ...search, ...next } });

  if (query.isPending) return <LoadingState label={t('state.loading')} />;
  if (query.isError)
    return (
      <ErrorState message={problemMessage(query.error, t('state.error.title'))} onRetry={() => void query.refetch()} />
    );
  const home = query.data;
  if (!home.view) return <NoHome />;

  const month = (iso: string) => date(iso, { month: 'long', year: 'numeric' });
  const range = (start: string | null, end: string | null) =>
    !start || !end
      ? ''
      : start.slice(0, 7) === end.slice(0, 7)
        ? month(start)
        : t('home.range', { start: month(start), end: month(end) });
  const periodic = home.tiles.some((tile) => !tile.as_of_today) || home.ranking != null;
  const updated = home.refreshed_at ? date(home.refreshed_at, { dateStyle: 'medium', timeStyle: 'short' }) : '';
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-1">
          <Greeting />
          <h1 className="text-heading-lg font-semibold">{t(HEADING[home.view] ?? 'home.title')}</h1>
        </div>
        <AskAiButton compact={false} />
      </div>
      <SetupCard />
      {home.views.length > 1 ? (
        <nav aria-label={t('home.views')} className="-mt-2 flex flex-wrap gap-2 border-b border-line">
          {home.views.map((v) => (
            <button
              key={v}
              type="button"
              aria-current={home.view === v ? 'page' : undefined}
              onClick={() => go({ view: v })}
              className={
                home.view === v
                  ? '-mb-px border-b-2 border-brand px-3 py-2 font-medium text-brand-text'
                  : 'px-3 py-2 text-ink-secondary hover:text-ink'
              }
            >
              {t(TAB[v] ?? 'home.title')}
            </button>
          ))}
        </nav>
      ) : null}
      {/* Homes whose figures are all of today (HR, My work) have no period to choose. */}
      {periodic ? (
        <>
          <div className="flex flex-wrap items-end gap-3">
            <SelectField
              id="home-period"
              label={t('home.period')}
              value={period}
              onChange={(e) => go({ period: e.target.value as Period })}
              options={PERIODS.map((p) => ({ value: p, label: t(PERIOD_LABEL[p]) }))}
            />
            <SelectField
              id="home-compare"
              label={t('home.compare')}
              value={compare}
              onChange={(e) => go({ compare: e.target.value as Compare })}
              options={COMPARES.map((c) => ({ value: c, label: t(COMPARE_LABEL[c]) }))}
            />
          </div>
          <p className="-mt-3 text-sm text-ink-secondary">
            {home.compare_start
              ? t('home.refreshed', {
                  range: range(home.start, home.end),
                  compared: range(home.compare_start, home.compare_end),
                  time: updated,
                })
              : t('home.refreshedAlone', { range: range(home.start, home.end), time: updated })}
          </p>
        </>
      ) : null}
      <Tiles home={home} compare={compare} />
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 lg:col-span-2">
          {home.ranking ? <Ranking lines={home.ranking} compare={compare} /> : null}
          {home.ageing ? <Ageing buckets={home.ageing} /> : null}
          {home.budgets ? <Budgets lines={home.budgets} /> : null}
          {home.stages ? <Stages lines={home.stages} /> : null}
          {home.away ? <Away lines={home.away} /> : null}
          {home.tasks ? <MyTasks tasks={home.tasks} /> : null}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <Attention home={home} />
          {home.leave ? <MyLeave lines={home.leave} /> : null}
        </div>
      </div>
      {home.capacity ? <Capacity rows={home.capacity} /> : null}
      {!home.tiles.length ? <EmptyState title={t('home.empty.title')} body={t('home.empty.body')} /> : null}
    </div>
  );
}
