/**
 * Time (S1.6a; SCREEN_SPECIFICATIONS S-41, FRONTEND_COMPONENT_SPECIFICATION §2.10 TimesheetGrid).
 *
 * - My week: lines by task across the work week (from the organization's policy), totals against capacity, cells
 *   that read durations the way people type them; saved on leaving a cell. A day list replaces the grid on phones.
 * - States: open, submitted (read-only, recall allowed), approved (locked), sent back (reason shown, editable).
 * - Approvers open a person's week from the approvals inbox or the team list, approve or send it back, and reopen an
 *   approved week with a reason (N-3).
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  Dialog,
  EmptyState,
  formatDuration,
  Icon,
  parseDuration,
  SelectField,
  StatusBadge,
  TextAreaField,
  type Tone,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useState } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { ifMatch, RecordState } from '../delivery/shared';
import { StartTimer, TaskTitle, TimerStrip, today } from './task';

type Sheet = Schemas['TimesheetOut'];
type Line = Schemas['TimeLineOut'];
type Day = Schemas['TimeDayOut'];

const route = getRouteApi('/app/time');
const TONE: Record<string, Tone> = { open: 'neutral', submitted: 'warning', approved: 'success', rejected: 'danger' };

export function TimesheetStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return <StatusBadge tone={TONE[status] ?? 'neutral'} label={t(`time.status.${status}` as MessageKey)} />;
}

function shiftDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

function useDuration() {
  const { locale } = useI18n();
  return (minutes: number, blankZero = false) => formatDuration(minutes, locale, blankZero);
}

/** One saved cell: the server answers with the whole week, which replaces the cached one. */
function useLog() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = async (line: Line, day: string, minutes: number, billable?: boolean) => {
    const key = `${line.task_id}:${day}`;
    try {
      const body = {
        task_id: line.task_id,
        date: day,
        minutes,
        own: true,
        ...(billable === undefined ? {} : { billable }),
      };
      await api.PUT('/api/v1/time/entries', { body });
      setErrors((all) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== key)));
      await queryClient.invalidateQueries();
    } catch (error) {
      const fields = fieldErrors(error, t);
      setErrors((all) => ({
        ...all,
        [key]: fields.minutes ?? fields.task_id ?? problemMessage(error, t('time.saveFailed')),
      }));
    }
  };
  return { save, errors, setErrors };
}

function DurationInput({
  id,
  label,
  minutes,
  disabled,
  invalid,
  onCommit,
  onInvalid,
}: {
  id: string;
  label: string;
  minutes: number;
  disabled: boolean;
  invalid: boolean;
  onCommit: (minutes: number) => void;
  onInvalid: () => void;
}) {
  const duration = useDuration();
  const [text, setText] = useState(duration(minutes, true));
  const commit = () => {
    const parsed = parseDuration(text);
    if (parsed === null) return onInvalid();
    if (parsed !== minutes) onCommit(parsed);
    setText(duration(parsed, true));
  };
  return (
    <input
      id={id}
      aria-label={label}
      aria-invalid={invalid || undefined}
      inputMode="decimal"
      autoComplete="off"
      disabled={disabled}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
      }}
      className="ns-tabular min-h-9 w-16 rounded-md border border-input bg-surface px-2 text-center disabled:bg-subtle disabled:text-ink-muted aria-[invalid]:border-danger"
    />
  );
}

function dayLabel(day: Day, f: ReturnType<typeof useI18n>): string {
  return f.date(day.date, { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' });
}

function dayNote(day: Day, t: ReturnType<typeof useI18n>['t']): string {
  if (day.leave) return t(day.leave === 'half' ? 'time.day.halfLeave' : 'time.day.leave');
  if (day.holiday) return t('time.day.holiday');
  if (!day.working) return t('time.day.off');
  return '';
}

function WeekGrid({ sheet, extra, allDays }: { sheet: Sheet; extra: Line[]; allDays: boolean }) {
  const f = useI18n();
  const { t } = f;
  const duration = useDuration();
  const { save, errors, setErrors } = useLog();
  const lines = [...sheet.lines, ...extra];
  const days = sheet.days.filter((d) => allDays || d.working || d.minutes > 0);
  const editable = sheet.can_edit;
  const now = today();
  const thisWeek = editable && now >= sheet.week_start && now <= sheet.week_end;
  const timed = (line: Line) => thisWeek && ['', 'to_do', 'in_progress', 'in_review'].includes(line.task_status);
  const cell = (line: Line, day: string) => line.cells.find((c) => c.date === day)?.minutes ?? 0;
  const billable = (line: Line, value: boolean) => {
    for (const c of line.cells) void save(line, c.date, c.minutes, value);
  };
  const invalid = (key: string) => setErrors((all) => ({ ...all, [key]: t('time.invalidDuration') }));
  const messages = Object.entries(errors);
  return (
    <>
      {/* Desktop and tablet: the grid */}
      <div className="hidden overflow-x-auto rounded-lg border border-line bg-surface md:block">
        <table className="w-full border-collapse text-sm">
          <caption className="sr-only">{t('time.gridCaption')}</caption>
          <thead>
            <tr className="border-b border-line text-start">
              <th scope="col" className="p-2 text-start font-medium">
                {t('time.line')}
              </th>
              {days.map((d) => (
                <th key={d.date} scope="col" className="p-2 text-center font-medium">
                  <span className="block">{dayLabel(d, f)}</span>
                  {dayNote(d, t) ? <span className="block text-xs text-ink-muted">{dayNote(d, t)}</span> : null}
                </th>
              ))}
              <th scope="col" className="p-2 text-end font-medium">
                {t('time.total')}
              </th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line) => (
              <tr key={line.task_id} className="border-b border-line">
                <th scope="row" className="p-2 text-start font-normal">
                  <span className="flex items-center justify-between gap-1">
                    <TaskTitle id={line.task_id} title={line.task_title} />
                    {timed(line) ? <StartTimer id={line.task_id} title={line.task_title} /> : null}
                  </span>
                  <span className="block text-xs text-ink-muted">
                    <bdi>{line.project_name || t('time.internal')}</bdi>
                  </span>
                  <label className="mt-1 flex items-center gap-1 text-xs text-ink-secondary">
                    <input
                      type="checkbox"
                      checked={line.billable}
                      disabled={!editable || !line.can_bill || line.cells.length === 0}
                      onChange={(e) => billable(line, e.target.checked)}
                    />
                    {t('time.billable')}
                  </label>
                </th>
                {days.map((d) => {
                  const key = `${line.task_id}:${d.date}`;
                  return (
                    <td key={d.date} className="p-1 text-center">
                      <DurationInput
                        key={`${key}:${cell(line, d.date)}`}
                        id={`cell-${key}`}
                        label={t('time.cellLabel', { task: line.task_title, day: dayLabel(d, f) })}
                        minutes={cell(line, d.date)}
                        disabled={!editable}
                        invalid={key in errors}
                        onCommit={(m) => void save(line, d.date, m)}
                        onInvalid={() => invalid(key)}
                      />
                    </td>
                  );
                })}
                <td className="ns-tabular p-2 text-end">{duration(line.minutes)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" className="p-2 text-start font-medium">
                {t('time.total')}
              </th>
              {days.map((d) => (
                <td key={d.date} className="ns-tabular p-2 text-center font-medium">
                  {duration(d.minutes)}
                </td>
              ))}
              <td className="ns-tabular p-2 text-end font-semibold">{duration(sheet.total_minutes)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      {/* Phones: one section per day */}
      <div className="flex flex-col gap-3 md:hidden">
        {days.map((d) => (
          <section key={d.date} aria-label={dayLabel(d, f)} className="rounded-lg border border-line bg-surface p-3">
            <h3 className="mb-2 flex justify-between font-medium">
              <span>
                {dayLabel(d, f)}
                {dayNote(d, t) ? <span className="ms-2 text-sm text-ink-muted">{dayNote(d, t)}</span> : null}
              </span>
              <span className="ns-tabular">{duration(d.minutes)}</span>
            </h3>
            {lines.length === 0 ? <p className="text-sm text-ink-muted">{t('time.noLines')}</p> : null}
            <ul className="flex flex-col gap-2">
              {lines.map((line) => {
                const key = `${line.task_id}:${d.date}`;
                return (
                  <li key={line.task_id} className="flex items-center justify-between gap-2">
                    <span className="min-w-0">
                      <bdi className="block truncate">{line.task_title}</bdi>
                      <bdi className="block truncate text-xs text-ink-muted">
                        {line.project_name || t('time.internal')}
                      </bdi>
                    </span>
                    {timed(line) ? <StartTimer id={line.task_id} title={line.task_title} /> : null}
                    <DurationInput
                      key={`m-${key}:${cell(line, d.date)}`}
                      id={`day-${key}`}
                      label={t('time.cellLabel', { task: line.task_title, day: dayLabel(d, f) })}
                      minutes={cell(line, d.date)}
                      disabled={!editable}
                      invalid={key in errors}
                      onCommit={(m) => void save(line, d.date, m)}
                      onInvalid={() => invalid(key)}
                    />
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
      {messages.length ? (
        <ul role="alert" className="flex flex-col gap-1 text-danger">
          {messages.map(([key, message]) => {
            const [task, day] = key.split(':');
            const line = lines.find((l) => l.task_id === task);
            const shown = sheet.days.find((d) => d.date === day);
            return (
              <li key={key}>
                {line && shown ? `${line.task_title} · ${dayLabel(shown, f)}: ` : ''}
                {message}
              </li>
            );
          })}
        </ul>
      ) : null}
    </>
  );
}

function Banner({ sheet }: { sheet: Sheet }) {
  const { t, date } = useI18n();
  if (sheet.status === 'rejected')
    return (
      <div role="status" className="rounded-md border border-danger bg-subtle p-3">
        <p className="font-medium">{t('time.rejectedTitle', { name: sheet.decided_by_name })}</p>
        {sheet.decision_comment ? (
          <p className="text-ink-secondary">
            <bdi>{sheet.decision_comment}</bdi>
          </p>
        ) : null}
      </div>
    );
  if (sheet.status === 'approved')
    return (
      <p role="status" className="flex items-center gap-2 rounded-md border border-line bg-subtle p-3">
        <Icon name="lock" />
        {t('time.approvedLocked', {
          name: sheet.decided_by_name,
          date: sheet.decided_at ? date(sheet.decided_at) : '',
        })}
      </p>
    );
  if (sheet.status === 'submitted')
    return (
      <p role="status" className="rounded-md border border-line bg-subtle p-3">
        {sheet.can_recall ? t('time.submittedNote') : t('time.submittedBy', { name: sheet.person_name })}
      </p>
    );
  if (sheet.reopen_reason)
    return (
      <p role="status" className="rounded-md border border-line bg-subtle p-3">
        {t('time.reopened')} <bdi>{sheet.reopen_reason}</bdi>
      </p>
    );
  return null;
}

function Summary({ sheet }: { sheet: Sheet }) {
  const { t } = useI18n();
  const duration = useDuration();
  return (
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
      <div className="rounded-lg border border-line bg-surface p-3">
        <dt className="text-sm text-ink-muted">{t('time.logged')}</dt>
        <dd className="ns-tabular text-heading-sm font-semibold">{duration(sheet.total_minutes)}</dd>
      </div>
      <div className="rounded-lg border border-line bg-surface p-3">
        <dt className="text-sm text-ink-muted">{t('time.capacity')}</dt>
        <dd className="ns-tabular text-heading-sm font-semibold">{duration(sheet.capacity_minutes)}</dd>
      </div>
      <div className="rounded-lg border border-line bg-surface p-3">
        <dt className="text-sm text-ink-muted">{t('time.billableTotal')}</dt>
        <dd className="ns-tabular text-heading-sm font-semibold">{duration(sheet.billable_minutes)}</dd>
      </div>
      <div className="rounded-lg border border-line bg-surface p-3">
        <dt className="text-sm text-ink-muted">{t('time.leave')}</dt>
        <dd className="ns-tabular text-heading-sm font-semibold">{duration(sheet.leave_minutes)}</dd>
      </div>
    </dl>
  );
}

function ReasonDialog({
  title,
  label,
  confirm,
  onSubmit,
  onClose,
}: {
  title: string;
  label: string;
  confirm: string;
  onSubmit: (text: string) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const [text, setText] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const [error, setError] = useState<string | undefined>();
  const send = async () => {
    try {
      await onSubmit(text);
      onClose();
    } catch (caught) {
      const fields = fieldErrors(caught, t);
      setError(fields.reason ?? fields.comment);
      setFailure(problemMessage(caught, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={title}>
      <div className="flex flex-col gap-3">
        <TextAreaField
          id="time-reason"
          label={label}
          value={text}
          error={error}
          onChange={(e) => setText(e.target.value)}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" onClick={() => void send()}>
            {confirm}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

function Actions({ sheet }: { sheet: Sheet }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const [asking, setAsking] = useState<'reject' | 'reopen' | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const submit = () =>
    run(() =>
      api.POST('/api/v1/time/week/submit', {
        body: { week_start: sheet.week_start },
        params: { header: ifMatch(sheet.version) },
      }),
    );
  const recall = () =>
    run(() =>
      api.POST('/api/v1/timesheets/{timesheet_id}/recall', {
        params: { path: { timesheet_id: sheet.id ?? '' }, header: ifMatch(sheet.version) },
      }),
    );
  const decide = (decision: 'approve' | 'reject', comment = '') =>
    api.POST('/api/v1/approvals/{request_id}/decide', {
      params: { path: { request_id: sheet.approval_id ?? '' } },
      body: { decision, comment },
    });
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        {sheet.can_submit ? (
          <Button variant="primary" onClick={() => void submit()}>
            {t('time.submit')}
          </Button>
        ) : null}
        {sheet.can_recall ? <Button onClick={() => void recall()}>{t('time.recall')}</Button> : null}
        {sheet.can_decide && sheet.approval_id ? (
          <>
            <Button variant="primary" onClick={() => void run(() => decide('approve'))}>
              {t('time.approve')}
            </Button>
            <Button onClick={() => setAsking('reject')}>{t('time.reject')}</Button>
          </>
        ) : null}
        {sheet.can_reopen ? <Button onClick={() => setAsking('reopen')}>{t('time.reopen')}</Button> : null}
      </div>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {asking === 'reject' ? (
        <ReasonDialog
          title={t('time.rejectTitle')}
          label={t('time.rejectReason')}
          confirm={t('time.reject')}
          onClose={() => setAsking(null)}
          onSubmit={async (comment) => {
            await decide('reject', comment);
            await queryClient.invalidateQueries();
          }}
        />
      ) : null}
      {asking === 'reopen' ? (
        <ReasonDialog
          title={t('time.reopenTitle')}
          label={t('time.reopenReason')}
          confirm={t('time.reopen')}
          onClose={() => setAsking(null)}
          onSubmit={async (reason) => {
            await api.POST('/api/v1/timesheets/{timesheet_id}/reopen', {
              params: { path: { timesheet_id: sheet.id ?? '' }, header: ifMatch(sheet.version) },
              body: { reason },
            });
            await queryClient.invalidateQueries();
          }}
        />
      ) : null}
    </div>
  );
}

function SheetBody({ sheet, mine }: { sheet: Sheet; mine: boolean }) {
  const { t } = useI18n();
  const [added, setAdded] = useState<Line[]>([]);
  const [allDays, setAllDays] = useState(false);
  const extra = added.filter((a) => !sheet.lines.some((l) => l.task_id === a.task_id));
  const options = sheet.options.filter((o) => !extra.some((a) => a.task_id === o.task_id));
  const add = (taskIds: string[]) =>
    setAdded([
      ...added,
      ...options
        .filter((o) => taskIds.includes(o.task_id))
        .map((o) => ({
          task_id: o.task_id,
          task_title: o.task_title,
          task_status: '',
          project_id: null,
          project_name: o.project_name,
          billable: o.can_bill,
          can_bill: o.can_bill,
          minutes: 0,
          cells: [],
        })),
    ]);
  // "Copy last week's tasks": the lines without their time, for tasks still open
  const previous = $api.useQuery(
    'get',
    '/api/v1/time/week',
    { params: { query: { date: shiftDays(sheet.week_start, -7) } } },
    { enabled: mine && sheet.can_edit },
  );
  const lastWeek = (previous.data?.lines ?? [])
    .map((l) => l.task_id)
    .filter((id) => options.some((o) => o.task_id === id));
  return (
    <div className="flex flex-col gap-4">
      <Banner sheet={sheet} />
      <Summary sheet={sheet} />
      {sheet.lines.length + extra.length === 0 && !sheet.can_edit ? (
        <EmptyState title={t('time.emptyTitle')} body={t('time.emptyBody')} />
      ) : (
        <WeekGrid sheet={sheet} extra={extra} allDays={allDays} />
      )}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-wrap items-end gap-3">
          {mine && sheet.can_edit && options.length ? (
            <SelectField
              id="time-add-line"
              label={t('time.addLine')}
              value=""
              options={[
                { value: '', label: t('time.chooseTask') },
                ...options.map((o) => ({
                  value: o.task_id,
                  label: o.project_name ? `${o.task_title} · ${o.project_name}` : o.task_title,
                })),
              ]}
              onChange={(e) => add([e.target.value])}
            />
          ) : null}
          {lastWeek.length ? (
            <Button onClick={() => add(lastWeek)}>
              <Icon name="copy" />
              {t('time.copyLastWeek')}
            </Button>
          ) : null}
          <label className="flex min-h-9 items-center gap-2">
            <input type="checkbox" checked={allDays} onChange={(e) => setAllDays(e.target.checked)} />
            {t('time.allDays')}
          </label>
        </div>
        <Actions sheet={sheet} />
      </div>
    </div>
  );
}

function MyWeek({ day }: { day: string | undefined }) {
  const f = useI18n();
  const { t } = f;
  const navigate = useNavigate();
  const query = $api.useQuery('get', '/api/v1/time/week', { params: { query: { date: day ?? today() } } });
  const sheet = query.data;
  const go = (to: string | undefined) => void navigate({ to: '/time', search: to ? { date: to } : {} });
  return (
    <RecordState query={query}>
      {sheet ? (
        <section aria-labelledby="time-week" className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <h2 id="time-week" className="text-heading-sm font-semibold">
                {t('time.weekOf', {
                  from: f.date(sheet.week_start, { day: 'numeric', month: 'short', timeZone: 'UTC' }),
                  to: f.date(sheet.week_end, { dateStyle: 'medium', timeZone: 'UTC' }),
                })}
              </h2>
              <TimesheetStatus status={sheet.status} />
            </div>
            <nav aria-label={t('time.weeks')} className="flex gap-2">
              <Button compact onClick={() => go(shiftDays(sheet.week_start, -7))}>
                <Icon name="chevronPrevious" />
                {t('time.previousWeek')}
              </Button>
              <Button compact onClick={() => go(undefined)}>
                {t('time.thisWeek')}
              </Button>
              <Button compact onClick={() => go(shiftDays(sheet.week_start, 7))}>
                {t('time.nextWeek')}
                <Icon name="chevronNext" />
              </Button>
            </nav>
          </div>
          <TimerStrip />
          <SheetBody key={sheet.week_start} sheet={sheet} mine />
        </section>
      ) : null}
    </RecordState>
  );
}

function PersonWeek({ id }: { id: string }) {
  const f = useI18n();
  const { t } = f;
  const query = $api.useQuery('get', '/api/v1/timesheets/{timesheet_id}', {
    params: { path: { timesheet_id: id } },
  });
  const sheet = query.data;
  return (
    <RecordState query={query}>
      {sheet ? (
        <section aria-labelledby="time-person" className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <Link to="/time" search={{ view: 'team' }} className="text-sm text-brand-text">
              {t('time.backToTeam')}
            </Link>
            <h2 id="time-person" className="text-heading-sm font-semibold">
              {t('time.personWeek', {
                name: sheet.person_name,
                from: f.date(sheet.week_start, { dateStyle: 'medium', timeZone: 'UTC' }),
              })}
            </h2>
            <TimesheetStatus status={sheet.status} />
          </div>
          <SheetBody sheet={sheet} mine={false} />
        </section>
      ) : null}
    </RecordState>
  );
}

const FILTERS = ['submitted', 'approved', 'rejected', 'open'] as const;

function TeamWeeks() {
  const f = useI18n();
  const { t } = f;
  const duration = useDuration();
  const [status, setStatus] = useState<(typeof FILTERS)[number]>('submitted');
  const query = $api.useQuery('get', '/api/v1/timesheets', { params: { query: { 'filter[status]': status } } });
  const rows = query.data ?? [];
  return (
    <section aria-labelledby="time-team" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 id="time-team" className="text-heading-sm font-semibold">
          {t('time.teamTitle')}
        </h2>
        <SelectField
          id="time-team-status"
          label={t('time.filterStatus')}
          value={status}
          options={FILTERS.map((s) => ({ value: s, label: t(`time.status.${s}` as MessageKey) }))}
          onChange={(e) => setStatus(e.target.value as (typeof FILTERS)[number])}
        />
      </div>
      {rows.length === 0 ? (
        <EmptyState title={t('time.teamEmpty')} body={t('time.teamEmptyBody')} />
      ) : (
        <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
          {rows.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <Link to="/time" search={{ timesheet: r.id }} className="text-brand-text">
                <bdi>{r.person_name}</bdi> · {f.date(r.week_start, { dateStyle: 'medium', timeZone: 'UTC' })}
              </Link>
              <span className="flex items-center gap-3">
                <span className="ns-tabular">
                  {t('time.rowTotals', { total: duration(r.total_minutes), billable: duration(r.billable_minutes) })}
                </span>
                <TimesheetStatus status={r.status} />
              </span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function TimePage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const search = route.useSearch();
  const team = can('time:approve');
  const own = can('time:entry');
  const view = search.timesheet ? 'person' : search.view === 'team' || !own ? 'team' : 'mine';
  return (
    <>
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('time.title')}</h1>
        {own && team ? (
          <nav aria-label={t('time.views')} className="flex gap-2">
            <Link
              to="/time"
              search={{}}
              aria-current={view === 'mine' ? 'page' : undefined}
              className="rounded-md px-3 py-1.5 aria-[current=page]:bg-brand-subtle aria-[current=page]:font-medium"
            >
              {t('time.mine')}
            </Link>
            <Link
              to="/time"
              search={{ view: 'team' }}
              aria-current={view === 'team' ? 'page' : undefined}
              className="rounded-md px-3 py-1.5 aria-[current=page]:bg-brand-subtle aria-[current=page]:font-medium"
            >
              {t('time.team')}
            </Link>
          </nav>
        ) : null}
      </header>
      {view === 'person' && search.timesheet ? <PersonWeek id={search.timesheet} /> : null}
      {view === 'mine' ? <MyWeek day={search.date} /> : null}
      {view === 'team' ? <TeamWeeks /> : null}
    </>
  );
}
