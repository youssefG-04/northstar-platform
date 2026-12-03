/**
 * Time on a task (S1.6a): actual hours from its entries (D-8), the assignee's timer, and logging time for a day by the
 * assignee or the project's manager.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, Dialog, formatDuration, Icon, parseDuration, TextAreaField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { useMe } from '../delivery/shared';

type Task = Schemas['TaskOut'];

/** Today where the person is. */
export function today(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function LogDialog({ task, onClose }: { task: Task; onClose: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ date: today(), duration: '', note: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const minutes = parseDuration(form.duration);
    if (minutes === null || minutes === 0) {
      setErrors({ minutes: t('time.invalidDuration') });
      return;
    }
    try {
      await api.PUT('/api/v1/time/entries', {
        body: { task_id: task.id, date: form.date, minutes, add: true, ...(form.note ? { note: form.note } : {}) },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('time.logTitle')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <p className="text-sm text-ink-secondary">{t('time.logHelp', { name: task.assignee_name })}</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="log-date"
            type="date"
            label={t('time.date')}
            value={form.date}
            max={today()}
            error={errors.date}
            onChange={(e) => setForm({ ...form, date: e.target.value })}
          />
          <TextField
            id="log-duration"
            label={t('time.duration')}
            hint={t('time.durationHint')}
            inputMode="decimal"
            value={form.duration}
            error={errors.minutes ?? errors.task_id}
            onChange={(e) => setForm({ ...form, duration: e.target.value })}
          />
        </div>
        <TextAreaField
          id="log-note"
          label={t('time.note')}
          value={form.note}
          onChange={(e) => setForm({ ...form, note: e.target.value })}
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
          <Button type="submit" variant="primary">
            {t('time.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** A task's title, linked for those who may open task pages (some roles log time without them). */
export function TaskTitle({ id, title }: { id: string; title: string }) {
  const { can } = useAuth();
  if (!can('delivery.tasks:read')) return <bdi>{title}</bdi>;
  return (
    <Link to="/tasks/$taskId" params={{ taskId: id }} className="text-brand-text">
      <bdi>{title}</bdi>
    </Link>
  );
}

/** Start a timer on one's own task from its line in the week. */
export function StartTimer({ id, title }: { id: string; title: string }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const timer = $api.useQuery('get', '/api/v1/time/timer');
  if (!timer.data || timer.data.timer?.task_id === id) return null;
  const start = async () => {
    setFailure(null);
    try {
      await api.POST('/api/v1/time/timer', { body: { task_id: id, today: today() } });
      await queryClient.invalidateQueries();
    } catch (error) {
      const fields = fieldErrors(error, t);
      setFailure(fields.task_id ?? fields.minutes ?? problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <>
      <button
        type="button"
        aria-label={t('time.startTimerOn', { task: title })}
        title={t('time.startTimer')}
        onClick={() => void start()}
        className="inline-flex size-7 items-center justify-center rounded-md text-ink-secondary hover:bg-hover"
      >
        <Icon name="play" size={16} />
      </button>
      {failure ? (
        <span role="alert" className="block text-sm text-danger">
          {failure}
        </span>
      ) : null}
    </>
  );
}

/** One's running timer, wherever it was started: stop it (saving the time) or discard it. */
export function TimerStrip() {
  const f = useI18n();
  const { t } = f;
  const { can } = useAuth();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const query = $api.useQuery('get', '/api/v1/time/timer', {}, { enabled: can('time:entry') });
  const running = query.data?.timer;
  if (!running) return null;
  const stop = async (discard: boolean) => {
    setFailure(null);
    try {
      await api.POST('/api/v1/time/timer/stop', { body: { discard, today: today() } });
      await queryClient.invalidateQueries();
    } catch (error) {
      const fields = fieldErrors(error, t);
      setFailure(fields.minutes ?? fields.task_id ?? problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <div className="flex flex-col gap-2 rounded-md border border-line bg-subtle p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p role="status">
          <TaskTitle id={running.task_id} title={running.task_title} /> ·{' '}
          {t('time.timerRunning', { time: f.date(running.started_at, { timeStyle: 'short' }) })}
        </p>
        <div className="flex gap-2">
          <Button compact onClick={() => void stop(false)}>
            <Icon name="stop" />
            {t('time.stopTimer')}
          </Button>
          <Button compact onClick={() => void stop(true)}>
            {t('time.discardTimer')}
          </Button>
        </div>
      </div>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
    </div>
  );
}

export function TaskTime({ task }: { task: Task }) {
  const { t, locale } = useI18n();
  const { can } = useAuth();
  const me = useMe();
  const queryClient = useQueryClient();
  const [logging, setLogging] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const totals = $api.useQuery('get', '/api/v1/time/tasks/{task_id}', { params: { path: { task_id: task.id } } });
  const mine = task.assignee_id === me && can('time:entry');
  const timer = $api.useQuery('get', '/api/v1/time/timer', {}, { enabled: mine });
  const onThis = timer.data?.timer?.task_id === task.id;
  const mayLog = totals.data?.can_log ?? false; // D-8, decided by the server
  const duration = (m: number) => formatDuration(m, locale);
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(fieldErrors(error, t).minutes ?? problemMessage(error, t('state.error.title')));
    }
  };
  const data = totals.data;
  if (!data && !mayLog) return null;
  return (
    <section aria-labelledby="task-time" className="mb-6 flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="task-time" className="text-heading-sm font-semibold">
          {t('time.taskTitle')}
        </h2>
        <div className="flex flex-wrap gap-2">
          {mine && mayLog && !onThis ? (
            <Button
              onClick={() =>
                void run(() => api.POST('/api/v1/time/timer', { body: { task_id: task.id, today: today() } }))
              }
            >
              <Icon name="play" />
              {t('time.startTimer')}
            </Button>
          ) : null}
          {mayLog ? (
            <Button onClick={() => setLogging(true)}>
              <Icon name="clock" />
              {t('time.log')}
            </Button>
          ) : null}
        </div>
      </div>
      <TimerStrip />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {data ? (
        <dl className="grid gap-4 sm:grid-cols-4">
          <div>
            <dt className="text-sm text-ink-muted">{t('time.logged')}</dt>
            <dd className="ns-tabular">{duration(data.minutes)}</dd>
          </div>
          <div>
            <dt className="text-sm text-ink-muted">{t('time.billableTotal')}</dt>
            <dd className="ns-tabular">{duration(data.billable_minutes)}</dd>
          </div>
          <div>
            <dt className="text-sm text-ink-muted">{t('time.approvedTotal')}</dt>
            <dd className="ns-tabular">{duration(data.approved_minutes)}</dd>
          </div>
          <div>
            <dt className="text-sm text-ink-muted">{t('time.byPerson')}</dt>
            <dd>
              {data.people.length === 0
                ? '—'
                : data.people.map((p) => (
                    <span key={p.membership_id} className="block">
                      <bdi>{p.name}</bdi> · <span className="ns-tabular">{duration(p.minutes)}</span>
                    </span>
                  ))}
            </dd>
          </div>
        </dl>
      ) : null}
      {logging ? <LogDialog task={task} onClose={() => setLogging(false)} /> : null}
    </section>
  );
}
