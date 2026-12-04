/**
 * Schedule (S1.6b; SCREEN_SPECIFICATIONS S-40, FRONTEND_COMPONENT_SPECIFICATION §2.9 ResourceScheduler).
 *
 * - People by week: confirmed work against capacity, with leave and holidays hatched. Tentative work is a line of its
 *   own and is never added to confirmed work (N-11). Over 100% shows an icon and text.
 * - The grid is one tab stop; arrow keys move between weeks, Enter opens the week's bookings. Bookings can be dragged
 *   to another week or person; the booking dialog does the same without dragging (WCAG 2.5.7).
 * - On phones: a read-only list by person.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Button, Dialog, EmptyState, formatDuration, Icon } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, useNavigate } from '@tanstack/react-router';
import { Fragment, useRef, useState, type KeyboardEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { ifMatch, RecordState } from '../delivery/shared';
import { today } from '../time/task';
import { BookingDialog, ConfirmDealDialog, type Draft } from './booking';

type Capacity = Schemas['TeamCapacityOut'];
type Person = Schemas['CapacityPersonOut'];
type Cell = Schemas['CapacityCellOut'];
export type Booking = Schemas['BookingOut'];

const WEEKS = 6;
const route = getRouteApi('/app/schedule');

function shiftDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

const inWeek = (b: Booking, week: string) => b.week_start >= week && b.week_start <= shiftDays(week, 6);

export function useWeek() {
  const f = useI18n();
  return (iso: string) => f.date(iso, { day: 'numeric', month: 'short', timeZone: 'UTC' });
}

function useHours() {
  const { locale } = useI18n();
  return (minutes: number) => formatDuration(minutes, locale);
}

function Load({ cell, tentative }: { cell: Cell; tentative: boolean }) {
  const { t } = useI18n();
  const hours = useHours();
  const share = cell.capacity_minutes ? Math.min(100, (cell.confirmed_minutes / cell.capacity_minutes) * 100) : 0;
  return (
    <>
      <span className="ns-tabular flex items-center justify-center gap-1">
        {cell.over ? <Icon name="alert" size={14} className="text-danger" /> : null}
        {hours(cell.confirmed_minutes)} / {hours(cell.capacity_minutes)}
      </span>
      <span aria-hidden className="mt-1 block h-1.5 w-full overflow-hidden rounded-full bg-subtle">
        <span
          className={`block h-full ${cell.over ? 'bg-danger-solid' : 'bg-success'}`}
          style={{ inlineSize: `${cell.over ? 100 : share}%` }}
        />
      </span>
      {cell.over ? <span className="block text-xs text-danger">{t('schedule.over')}</span> : null}
      {tentative && cell.tentative_minutes ? (
        <span className="mt-1 block rounded border border-dashed border-input text-xs text-ink-secondary">
          {t('schedule.tentativeOnly', { hours: hours(cell.tentative_minutes) })}
        </span>
      ) : null}
      {cell.leave_minutes ? (
        <span className="ns-hatched mt-1 block rounded text-xs text-ink-secondary">
          {t('schedule.leaveHours', { hours: hours(cell.leave_minutes) })}
        </span>
      ) : null}
      {cell.holidays ? (
        <span className="ns-hatched mt-1 block rounded text-xs text-ink-secondary">
          {t('schedule.holidays', { count: cell.holidays })}
        </span>
      ) : null}
    </>
  );
}

export function BookingChip({ booking, onOpen }: { booking: Booking; onOpen: () => void }) {
  const { t } = useI18n();
  const hours = useHours();
  const name = booking.work_name || t('schedule.otherDeal');
  const tentative = booking.confidence === 'tentative';
  return (
    <button
      type="button"
      draggable={booking.can_edit}
      onDragStart={(e) => e.dataTransfer.setData('text/plain', booking.id)}
      onClick={onOpen}
      className={`block w-full truncate rounded border px-1.5 py-1 text-start text-xs ${
        tentative ? 'border-dashed border-input bg-surface' : 'border-brand bg-brand-subtle'
      }`}
    >
      <bdi>{name}</bdi> · <span className="ns-tabular">{hours(booking.minutes)}</span>
      {tentative ? <span className="block text-ink-secondary">{t('schedule.tentative')}</span> : null}
    </button>
  );
}

function groups(people: Person[]): [string, Person[]][] {
  const found = new Map<string, Person[]>();
  for (const p of people) found.set(p.unit?.id ?? '', [...(found.get(p.unit?.id ?? '') ?? []), p]);
  return [...found];
}

function Grid({
  view,
  bookings,
  tentative,
  onOpenWeek,
  onOpenBooking,
  onMove,
}: {
  view: Capacity;
  bookings: Booking[];
  tentative: boolean;
  onOpenWeek: (person: Person, week: string) => void;
  onOpenBooking: (booking: Booking) => void;
  onMove: (id: string, person: Person, week: string) => void;
}) {
  const { t, locale } = useI18n();
  const week = useWeek();
  const table = useRef<HTMLTableElement>(null);
  const [active, setActive] = useState<[number, number]>([0, 0]);
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set());
  const order = groups(view.people).flatMap(([, people]) => people);
  const rtl = locale === 'ar';
  const stop = Math.min(active[0], order.length - 1); // the one tab stop survives a shorter list
  const move = (event: KeyboardEvent, row: number, col: number) => {
    const step: Record<string, [number, number]> = {
      ArrowUp: [-1, 0],
      ArrowDown: [1, 0],
      ArrowLeft: [0, rtl ? 1 : -1],
      ArrowRight: [0, rtl ? -1 : 1],
    };
    const by = step[event.key];
    const target: [number, number] | null = by
      ? [row + by[0], col + by[1]]
      : event.key === 'Home'
        ? [row, 0]
        : event.key === 'End'
          ? [row, view.weeks.length - 1]
          : null;
    if (!target || target[0] < 0 || target[1] < 0 || target[0] >= order.length || target[1] >= view.weeks.length)
      return;
    event.preventDefault();
    setActive(target);
    table.current?.querySelector<HTMLElement>(`[data-cell="${target[0]}:${target[1]}"]`)?.focus();
  };
  const toggle = (id: string) => {
    const next = new Set(open);
    if (!next.delete(id)) next.add(id);
    setOpen(next);
  };
  return (
    <div className="hidden overflow-x-auto rounded-lg border border-line bg-surface md:block">
      <table ref={table} role="grid" className="w-full table-fixed border-collapse text-sm">
        <caption className="sr-only">{t('schedule.gridCaption')}</caption>
        <thead>
          <tr className="border-b border-line">
            <th scope="col" className="w-48 p-2 text-start font-medium">
              {t('schedule.person')}
            </th>
            {view.weeks.map((w) => (
              <th key={w.start} scope="col" className="w-32 p-2 text-center font-medium">
                {week(w.start)}
              </th>
            ))}
          </tr>
        </thead>
        {groups(view.people).map(([unit, people]) => (
          <tbody key={unit}>
            <tr className="border-b border-line bg-subtle">
              <th scope="colgroup" colSpan={view.weeks.length + 1} className="p-2 text-start font-medium">
                <bdi>
                  {people[0]?.unit
                    ? (rtl ? people[0].unit.name_ar : people[0].unit.name_en) || people[0].unit.name_en
                    : t('schedule.noTeam')}
                </bdi>
              </th>
            </tr>
            {people.map((p) => {
              const row = order.indexOf(p);
              const expanded = open.has(p.membership_id);
              const own = bookings.filter((b) => b.membership_id === p.membership_id);
              return (
                <Fragment key={p.membership_id}>
                  <tr className="border-b border-line">
                    <th scope="row" className="p-2 text-start align-top font-normal">
                      <bdi className="block truncate">{p.name}</bdi>
                      {own.length ? (
                        <button
                          type="button"
                          aria-expanded={expanded}
                          onClick={() => toggle(p.membership_id)}
                          className="text-start text-xs text-brand-text underline"
                        >
                          {t(expanded ? 'schedule.hideWork' : 'schedule.showWork')}
                          <span className="sr-only"> · {p.name}</span>
                        </button>
                      ) : null}
                    </th>
                    {p.cells.map((c, col) => (
                      <td key={c.week_start} className="p-1 align-top">
                        <button
                          type="button"
                          data-cell={`${row}:${col}`}
                          tabIndex={stop === row && active[1] === col ? 0 : -1}
                          onFocus={() => setActive([row, col])}
                          onKeyDown={(e) => move(e, row, col)}
                          onClick={() => onOpenWeek(p, c.week_start)}
                          onDragOver={(e) => e.preventDefault()}
                          onDrop={(e) => {
                            e.preventDefault();
                            onMove(e.dataTransfer.getData('text/plain'), p, c.week_start);
                          }}
                          className="w-full rounded-md border border-transparent p-1 text-center hover:border-input"
                        >
                          <span className="sr-only">
                            {t('schedule.cell', { name: p.name, week: week(c.week_start) })}{' '}
                          </span>
                          <Load cell={c} tentative={tentative} />
                        </button>
                      </td>
                    ))}
                  </tr>
                  {expanded ? (
                    <tr className="border-b border-line">
                      <td className="p-2 text-xs text-ink-muted">{t('schedule.work')}</td>
                      {p.cells.map((c) => (
                        <td key={c.week_start} className="p-1 align-top">
                          <span className="flex flex-col gap-1">
                            {own
                              .filter((b) => inWeek(b, c.week_start) && (tentative || b.confidence === 'confirmed'))
                              .map((b) => (
                                <BookingChip key={b.id} booking={b} onOpen={() => onOpenBooking(b)} />
                              ))}
                          </span>
                        </td>
                      ))}
                    </tr>
                  ) : null}
                </Fragment>
              );
            })}
          </tbody>
        ))}
      </table>
    </div>
  );
}

/** Phones: each person's weeks that hold something, to read. */
function PhoneList({ view, bookings, tentative }: { view: Capacity; bookings: Booking[]; tentative: boolean }) {
  const { t } = useI18n();
  const week = useWeek();
  const hours = useHours();
  const busy = (c: Cell) => c.confirmed_minutes || c.leave_minutes || (tentative && c.tentative_minutes);
  const people = view.people
    .map((p) => ({ ...p, cells: p.cells.filter((c) => Boolean(busy(c))) }))
    .filter((p) => p.cells.length);
  if (!people.length)
    return (
      <div className="md:hidden">
        <EmptyState title={t('schedule.nothing')} body={t('schedule.nothingBody')} />
      </div>
    );
  return (
    <ul className="flex flex-col gap-3 md:hidden">
      {people.map((p) => (
        <li key={p.membership_id} className="rounded-lg border border-line bg-surface p-3">
          <h2 className="font-medium">
            <bdi>{p.name}</bdi>
          </h2>
          <ul className="mt-2 flex flex-col gap-3">
            {p.cells.map((c) => (
              <li key={c.week_start} className="text-sm">
                <h3 className="text-ink-muted">{t('schedule.weekStarting', { week: week(c.week_start) })}</h3>
                <Load cell={c} tentative={tentative} />
                {bookings
                  .filter((b) => b.membership_id === p.membership_id && inWeek(b, c.week_start))
                  .filter((b) => tentative || b.confidence === 'confirmed')
                  .map((b) => (
                    <span key={b.id} className="block text-ink-secondary">
                      <bdi>{b.work_name || t('schedule.otherDeal')}</bdi> · {hours(b.minutes)}
                      {b.confidence === 'tentative' ? ` · ${t('schedule.tentative')}` : ''}
                    </span>
                  ))}
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  );
}

function Summary({ view }: { view: Capacity }) {
  const { t, number } = useI18n();
  const hours = useHours();
  const sum = (pick: (c: Cell) => number) => view.totals.reduce((all, c) => all + pick(c), 0);
  const capacity = sum((c) => c.capacity_minutes);
  const confirmed = sum((c) => c.confirmed_minutes);
  const share = capacity ? number(confirmed / capacity, { style: 'percent' }) : '—';
  const facts: [string, string][] = [
    [t('schedule.capacity'), hours(capacity)],
    [t('schedule.confirmed'), `${hours(confirmed)} (${share})`],
    [t('schedule.tentative'), hours(sum((c) => c.tentative_minutes))],
    [t('schedule.overAllocated'), number(view.over_allocated)],
  ];
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      {facts.map(([label, value]) => (
        <div key={label} className="rounded-lg border border-line bg-surface p-3">
          <dt className="text-sm text-ink-muted">{label}</dt>
          <dd className="ns-tabular text-heading-sm font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Unfilled({ view, bookings, onOpen }: { view: Capacity; bookings: Booking[]; onOpen: (b: Booking) => void }) {
  const { t, locale } = useI18n();
  const week = useWeek();
  if (!view.roles.length) return null;
  return (
    <section
      aria-labelledby="schedule-unfilled"
      className="hidden rounded-lg border border-line bg-surface p-4 md:block"
    >
      <h2 id="schedule-unfilled" className="mb-2 font-medium">
        {t('schedule.unfilled')}
      </h2>
      <ul className="flex flex-col gap-3">
        {view.roles.map((r) => (
          <li key={r.job_role.id}>
            <bdi>{(locale === 'ar' ? r.job_role.name_ar : r.job_role.name_en) || r.job_role.name_en}</bdi>
            <ul className="mt-1 flex flex-wrap gap-2">
              {bookings
                .filter((b) => b.job_role?.id === r.job_role.id)
                .map((b) => (
                  <li key={b.id} className="w-44">
                    <span className="text-xs text-ink-muted">{week(b.week_start)}</span>
                    <BookingChip booking={b} onOpen={() => onOpen(b)} />
                  </li>
                ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function SchedulePage() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const search = route.useSearch();
  const week = useWeek();
  const [tentative, setTentative] = useState(true);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [chosen, setChosen] = useState<{ person: Person; week: string } | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const range = { params: { query: { from: search.from ?? today(), weeks: WEEKS } } };
  const capacity = $api.useQuery('get', '/api/v1/capacity', range);
  const list = $api.useQuery('get', '/api/v1/bookings', range);
  const view = capacity.data;
  const bookings = list.data ?? [];
  const first = view?.weeks[0]?.start ?? '';
  const go = (from?: string) => void navigate({ to: '/schedule', search: from ? { from } : {} });
  const move = async (id: string, person: Person, to: string) => {
    const booking = bookings.find((b) => b.id === id);
    if (!booking || (booking.membership_id === person.membership_id && inWeek(booking, to))) return;
    setFailure(null);
    try {
      await api.PATCH('/api/v1/bookings/{booking_id}', {
        params: { path: { booking_id: id }, header: ifMatch(booking.version) },
        body: { membership_id: person.membership_id, job_role_id: null, week_start: to },
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(Object.values(fieldErrors(error, t))[0] ?? problemMessage(error, t('state.error.title')));
    }
  };
  const inCell = chosen
    ? bookings.filter((b) => b.membership_id === chosen.person.membership_id && inWeek(b, chosen.week))
    : [];
  return (
    <>
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('schedule.title')}</h1>
        {view?.can_manage ? (
          <div className="hidden gap-2 md:flex">
            {bookings.some((b) => b.opportunity_id && b.can_edit) ? (
              <Button onClick={() => setConfirming(true)}>{t('schedule.confirmDeal')}</Button>
            ) : null}
            <Button variant="primary" onClick={() => setDraft({ week: first })}>
              <Icon name="plus" />
              {t('schedule.book')}
            </Button>
          </div>
        ) : null}
      </header>
      <RecordState query={capacity}>
        {view ? (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <nav aria-label={t('schedule.weeks')} className="flex gap-2">
                <Button compact onClick={() => go(shiftDays(first, -7 * WEEKS))}>
                  <Icon name="chevronPrevious" />
                  {t('schedule.earlier')}
                </Button>
                <Button compact onClick={() => go()}>
                  {t('schedule.now')}
                </Button>
                <Button compact onClick={() => go(shiftDays(first, 7 * WEEKS))}>
                  {t('schedule.later')}
                  <Icon name="chevronNext" />
                </Button>
              </nav>
              <label className="flex min-h-9 items-center gap-2">
                <input type="checkbox" checked={tentative} onChange={(e) => setTentative(e.target.checked)} />
                {t('schedule.showTentative')}
              </label>
            </div>
            <Summary view={view} />
            {failure ? (
              <p role="alert" className="text-danger">
                {failure}
              </p>
            ) : null}
            <Grid
              view={view}
              bookings={bookings}
              tentative={tentative}
              onOpenWeek={(person, at) => setChosen({ person, week: at })}
              onOpenBooking={(booking) => setDraft({ week: booking.week_start, booking })}
              onMove={(id, person, to) => void move(id, person, to)}
            />
            <PhoneList view={view} bookings={bookings} tentative={tentative} />
            <Unfilled
              view={view}
              bookings={bookings}
              onOpen={(booking) => setDraft({ week: booking.week_start, booking })}
            />
          </div>
        ) : null}
      </RecordState>
      {chosen ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setChosen(null)}
          title={t('schedule.weekTitle', { name: chosen.person.name, week: week(chosen.week) })}
        >
          <div className="flex flex-col gap-3">
            {inCell.length ? (
              <ul className="flex flex-col gap-2">
                {inCell.map((b) => (
                  <li key={b.id}>
                    <BookingChip
                      booking={b}
                      onOpen={() => {
                        setChosen(null);
                        setDraft({ week: b.week_start, booking: b });
                      }}
                    />
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState title={t('schedule.nothing')} body={t('schedule.nothingBody')} />
            )}
            {view?.can_manage ? (
              <Button
                variant="primary"
                onClick={() => {
                  setChosen(null);
                  setDraft({ week: chosen.week, person: chosen.person.membership_id });
                }}
              >
                {t('schedule.book')}
              </Button>
            ) : null}
          </div>
        </Dialog>
      ) : null}
      {draft ? <BookingDialog draft={draft} onClose={() => setDraft(null)} /> : null}
      {confirming ? <ConfirmDealDialog bookings={bookings} onClose={() => setConfirming(false)} /> : null}
    </>
  );
}
