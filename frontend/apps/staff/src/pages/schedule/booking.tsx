/** Booking work (S1.6b): create, change, move, split and remove a booking, and turn a won deal's into confirmed work. */
import { $api, api } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Button, Dialog, formatDuration, parseDuration, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { ifMatch } from '../delivery/shared';
import type { Booking } from './index';

export interface Draft {
  week: string;
  person?: string;
  booking?: Booking;
}

const WEEK_MINUTES = 7 * 24 * 60;

/** One choice holds two kinds of id ("person:…" or "role:…"; "project:…" or "deal:…"). */
function pick(value: string, kind: string): string | null {
  return value.startsWith(`${kind}:`) ? value.slice(kind.length + 1) : null;
}

function useAction(onClose: () => void) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    setErrors({});
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return { run, errors, setErrors, failure };
}

function Failure({ children }: { children: ReactNode }) {
  return children ? (
    <p role="alert" className="text-danger">
      {children}
    </p>
  ) : null;
}

export function BookingDialog({ draft, onClose }: { draft: Draft; onClose: () => void }) {
  const { t, locale } = useI18n();
  const b = draft.booking;
  const readOnly = b !== undefined && !b.can_edit;
  const options = $api.useQuery('get', '/api/v1/bookings/options', {}, { enabled: !readOnly }).data;
  const { run, errors, setErrors, failure } = useAction(onClose);
  const [form, setForm] = useState({
    who: b?.membership_id ? `person:${b.membership_id}` : b?.job_role ? `role:${b.job_role.id}` : '',
    what: b?.project_id ? `project:${b.project_id}` : b?.opportunity_id ? `deal:${b.opportunity_id}` : '',
    tentative: b?.confidence === 'tentative',
    week: draft.week,
    weeks: '1',
    hours: b ? formatDuration(b.minutes, locale) : '',
    note: b?.note ?? '',
    reason: b?.override_reason ?? '',
    part: '',
  });
  const who = form.who || (draft.person ? `person:${draft.person}` : '');
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const deal = form.what.startsWith('deal:');
  const roleName = (r: { name_en: string; name_ar: string }) => (locale === 'ar' ? r.name_ar : r.name_en) || r.name_en;
  const people = [
    { value: '', label: t('schedule.choose') },
    ...(options?.people ?? []).map((p) => ({ value: `person:${p.id}`, label: p.name })),
    ...(options?.roles ?? []).map((r) => ({ value: `role:${r.id}`, label: t('schedule.role', { name: roleName(r) }) })),
  ];
  const work = [
    { value: '', label: t('schedule.choose') },
    ...(options?.projects ?? []).map((p) => ({ value: `project:${p.id}`, label: p.name })),
    ...(options?.deals ?? []).map((d) => ({ value: `deal:${d.id}`, label: t('schedule.deal', { name: d.name }) })),
  ];
  const minutesOf = (text: string): number | null => {
    const minutes = parseDuration(text, WEEK_MINUTES);
    if (minutes) return minutes;
    setErrors({ minutes: t('schedule.invalidHours') });
    return null;
  };
  const target = {
    membership_id: pick(who, 'person'),
    job_role_id: pick(who, 'role'),
  };
  const save = async (event: FormEvent) => {
    event.preventDefault();
    const minutes = minutesOf(form.hours);
    if (minutes === null) return;
    const body = {
      ...target,
      project_id: pick(form.what, 'project'),
      opportunity_id: pick(form.what, 'deal'),
      confidence: deal || form.tentative ? ('tentative' as const) : ('confirmed' as const),
      week_start: form.week,
      minutes,
      note: form.note,
      override_reason: form.reason,
    };
    await run(() =>
      b
        ? api.PATCH('/api/v1/bookings/{booking_id}', {
            params: { path: { booking_id: b.id }, header: ifMatch(b.version) },
            body,
          })
        : api.POST('/api/v1/bookings', { body: { ...body, weeks: Number(form.weeks) || 1 } }),
    );
  };
  const split = async () => {
    const minutes = minutesOf(form.part);
    if (minutes === null || !b) return;
    await run(() =>
      api.POST('/api/v1/bookings/{booking_id}/split', {
        params: { path: { booking_id: b.id }, header: ifMatch(b.version) },
        body: { ...target, minutes, week_start: form.week, override_reason: form.reason },
      }),
    );
  };
  const remove = () =>
    b &&
    run(() =>
      api.DELETE('/api/v1/bookings/{booking_id}', {
        params: { path: { booking_id: b.id }, header: ifMatch(b.version) },
      }),
    );
  if (b && readOnly)
    return (
      <Dialog open onOpenChange={(open) => !open && onClose()} title={b.work_name || t('schedule.otherDeal')}>
        <p>
          {formatDuration(b.minutes, locale)} ·{' '}
          {t(b.confidence === 'tentative' ? 'schedule.tentative' : 'schedule.confirmed')}
        </p>
        {b.note ? (
          <p className="text-ink-secondary">
            <bdi>{b.note}</bdi>
          </p>
        ) : null}
      </Dialog>
    );
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t(b ? 'schedule.editTitle' : 'schedule.bookTitle')}>
      <form onSubmit={(e) => void save(e)} noValidate className="flex flex-col gap-4">
        <SelectField
          id="booking-who"
          label={t('schedule.who')}
          value={who}
          options={people}
          error={errors.membership_id ?? errors.job_role_id}
          onChange={(e) => set({ who: e.target.value })}
        />
        <SelectField
          id="booking-what"
          label={t('schedule.what')}
          value={form.what}
          options={work}
          error={errors.project_id ?? errors.opportunity_id ?? errors.confidence}
          onChange={(e) => set({ what: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <TextField
            id="booking-week"
            type="date"
            label={t('schedule.weekOf')}
            value={form.week}
            error={errors.week_start}
            onChange={(e) => set({ week: e.target.value })}
          />
          <TextField
            id="booking-hours"
            label={t('schedule.hoursPerWeek')}
            inputMode="decimal"
            value={form.hours}
            error={errors.minutes}
            onChange={(e) => set({ hours: e.target.value })}
          />
          {b ? null : (
            <TextField
              id="booking-weeks"
              type="number"
              min={1}
              max={26}
              label={t('schedule.numberOfWeeks')}
              value={form.weeks}
              error={errors.weeks}
              onChange={(e) => set({ weeks: e.target.value })}
            />
          )}
        </div>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={deal || form.tentative}
            disabled={deal}
            onChange={(e) => set({ tentative: e.target.checked })}
          />
          {t(deal ? 'schedule.dealIsTentative' : 'schedule.markTentative')}
        </label>
        <TextField
          id="booking-note"
          label={t('schedule.note')}
          value={form.note}
          onChange={(e) => set({ note: e.target.value })}
        />
        {errors.override_reason || form.reason ? (
          <TextField
            id="booking-reason"
            label={t('schedule.overrideReason')}
            value={form.reason}
            error={errors.override_reason}
            onChange={(e) => set({ reason: e.target.value })}
          />
        ) : null}
        {b ? (
          <fieldset className="flex flex-wrap items-end gap-2 rounded-md border border-line p-3">
            <legend className="px-1 text-sm">{t('schedule.split')}</legend>
            <p className="w-full text-sm text-ink-secondary">{t('schedule.splitHelp')}</p>
            <TextField
              id="booking-part"
              label={t('schedule.splitHours')}
              inputMode="decimal"
              value={form.part}
              onChange={(e) => set({ part: e.target.value })}
            />
            <Button type="button" onClick={() => void split()}>
              {t('schedule.split')}
            </Button>
          </fieldset>
        ) : null}
        <Failure>{failure}</Failure>
        <div className="flex flex-wrap justify-end gap-2">
          {b ? (
            <Button type="button" onClick={() => void remove()}>
              {t('schedule.remove')}
            </Button>
          ) : null}
          <Button type="button" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" variant="primary">
            {t(b ? 'common.save' : 'schedule.book')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function ConfirmDealDialog({ bookings, onClose }: { bookings: Booking[]; onClose: () => void }) {
  const { t } = useI18n();
  const options = $api.useQuery('get', '/api/v1/bookings/options').data;
  const { run, errors, failure } = useAction(onClose);
  const [form, setForm] = useState({ deal: '', project: '', reason: '' });
  const deals = new Map(
    bookings.filter((b) => b.opportunity_id && b.can_edit).map((b) => [b.opportunity_id ?? '', b.work_name]),
  );
  const choose = { value: '', label: t('schedule.choose') };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('schedule.confirmDeal')}>
      <div className="flex flex-col gap-4">
        <p className="text-sm text-ink-secondary">{t('schedule.confirmHelp')}</p>
        <SelectField
          id="confirm-deal"
          label={t('schedule.dealLabel')}
          value={form.deal}
          options={[choose, ...[...deals].map(([value, name]) => ({ value, label: name || t('schedule.otherDeal') }))]}
          error={errors.opportunity_id}
          onChange={(e) => setForm({ ...form, deal: e.target.value })}
        />
        <SelectField
          id="confirm-project"
          label={t('schedule.project')}
          value={form.project}
          options={[choose, ...(options?.projects ?? []).map((p) => ({ value: p.id, label: p.name }))]}
          error={errors.project_id}
          onChange={(e) => setForm({ ...form, project: e.target.value })}
        />
        {errors.override_reason || form.reason ? (
          <TextField
            id="confirm-reason"
            label={t('schedule.overrideReason')}
            value={form.reason}
            error={errors.override_reason}
            onChange={(e) => setForm({ ...form, reason: e.target.value })}
          />
        ) : null}
        <Failure>{failure}</Failure>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button
            variant="primary"
            disabled={!form.deal || !form.project}
            onClick={() =>
              void run(() =>
                api.POST('/api/v1/bookings/confirm', {
                  body: { opportunity_id: form.deal, project_id: form.project, override_reason: form.reason },
                }),
              )
            }
          >
            {t('schedule.confirmAction')}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
