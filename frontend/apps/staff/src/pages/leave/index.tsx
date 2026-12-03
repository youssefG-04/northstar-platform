/**
 * Leave (S1.2): balances, one's requests (with a live preview of counted days, A-7), cancellation (N-13), and the
 * team view for approvers. Approval itself happens in the approvals inbox.
 */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, EmptyState, Icon, LoadingState, SelectField, TextAreaField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { ApprovalStatus } from '../approvals';
import { fieldErrors } from '../commercial/shared';
import { unitName } from '../org/structure';

type Request = Schemas['LeaveRequestOut'];
type LeaveType = Schemas['LeaveTypeOut'];

function days(value: number | string, f: ReturnType<typeof useI18n>) {
  return f.t('leave.days', { count: Number(value) }); // ICU "#" formats the number in the reader's digits
}

function Balances() {
  const f = useI18n();
  const { t, locale } = f;
  const query = $api.useQuery('get', '/api/v1/leave/balances', { params: { query: {} } });
  if (query.isPending) return <LoadingState />;
  if ((query.error as unknown) instanceof ProblemError || !query.data) return null;
  return (
    <section aria-labelledby="leave-balances" className="flex flex-col gap-3">
      <h2 id="leave-balances" className="text-heading-sm font-semibold">
        {t('leave.balances')}
      </h2>
      <ul className="grid gap-3 sm:grid-cols-3">
        {query.data.map((b) => (
          <li key={b.leave_type_id} className="flex flex-col gap-1 rounded-lg border border-line bg-surface p-4">
            <span className="text-ink-secondary">
              <bdi>{unitName(b, locale)}</bdi> · {f.number(b.year, { useGrouping: false })}
            </span>
            <span className="ns-tabular text-heading-md font-semibold">{days(b.available, f)}</span>
            <span className="text-sm text-ink-muted">
              {t('leave.balanceDetail', {
                granted: f.number(Number(b.granted)),
                used: f.number(Number(b.used)),
                pending: f.number(Number(b.pending)),
              })}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function RequestDialog({ types, onClose }: { types: LeaveType[]; onClose: () => void }) {
  const f = useI18n();
  const { t, locale } = f;
  const queryClient = useQueryClient();
  const usable = types.filter((x) => !x.archived);
  const [form, setForm] = useState({
    leave_type_id: usable[0]?.id ?? '',
    start_date: '',
    end_date: '',
    start_half: false,
    end_half: false,
    reason: '',
  });
  const [preview, setPreview] = useState<Schemas['LeavePreviewOut'] | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const ready = Boolean(form.leave_type_id && form.start_date && form.end_date);
  const body = useMemo(() => ({ ...form, end_date: form.end_date || form.start_date }), [form]);
  useEffect(() => {
    if (!ready) return;
    const timer = window.setTimeout(() => {
      api
        .POST('/api/v1/leave/preview', { body })
        .then(({ data }) => {
          setPreview(data ?? null);
          setErrors({});
        })
        .catch((error: unknown) => {
          setPreview(null);
          setErrors(fieldErrors(error, t));
        });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [ready, body, t]);
  const chosen = usable.find((x) => x.id === form.leave_type_id);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!preview) return;
    try {
      await api.POST('/api/v1/leave/requests', { body: { ...body, units: String(preview.units) } });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const shown = ready && preview;
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('leave.new')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <SelectField
          id="leave-type"
          label={t('leave.type')}
          value={form.leave_type_id}
          options={usable.map((x) => ({ value: x.id, label: unitName(x, locale) }))}
          onChange={(e) => setForm({ ...form, leave_type_id: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="leave-start"
            type="date"
            label={t('leave.from')}
            value={form.start_date}
            error={errors.start_date}
            onChange={(e) => setForm({ ...form, start_date: e.target.value })}
          />
          <TextField
            id="leave-end"
            type="date"
            label={t('leave.to')}
            value={form.end_date}
            error={errors.end_date}
            onChange={(e) => setForm({ ...form, end_date: e.target.value })}
          />
        </div>
        <div className="flex flex-wrap gap-4">
          <label htmlFor="leave-start-half" className="flex items-center gap-2">
            <input
              id="leave-start-half"
              type="checkbox"
              checked={form.start_half}
              onChange={(e) => setForm({ ...form, start_half: e.target.checked })}
            />
            {t('leave.startHalf')}
          </label>
          <label htmlFor="leave-end-half" className="flex items-center gap-2">
            <input
              id="leave-end-half"
              type="checkbox"
              checked={form.end_half}
              onChange={(e) => setForm({ ...form, end_half: e.target.checked })}
            />
            {t('leave.endHalf')}
          </label>
        </div>
        <TextAreaField
          id="leave-reason"
          label={chosen?.sensitive ? t('leave.reasonPrivate') : t('leave.reason')}
          value={form.reason}
          onChange={(e) => setForm({ ...form, reason: e.target.value })}
        />
        <div role="status" aria-live="polite" className="rounded-md border border-line bg-subtle p-3">
          {shown ? (
            <>
              <p className="font-medium">{t('leave.counted', { days: days(preview.units, f) })}</p>
              {preview.available_after !== null && preview.available_after !== undefined ? (
                <p className="text-ink-secondary">{t('leave.after', { days: days(preview.available_after, f) })}</p>
              ) : null}
              {preview.problems.map((p) => (
                <p key={p} className="text-danger">
                  {t(`crm.error.${p}` as MessageKey)}
                </p>
              ))}
            </>
          ) : (
            <p className="text-ink-muted">{errors.end_date ?? t('leave.pickDates')}</p>
          )}
        </div>
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit" disabled={!shown || preview.problems.length > 0}>
            {t('leave.submit')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function RequestRow({ request, showPerson }: { request: Request; showPerson: boolean }) {
  const f = useI18n();
  const { t, locale, date } = f;
  const queryClient = useQueryClient();
  const [cancelling, setCancelling] = useState(false);
  const [reason, setReason] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const cancel = async () => {
    try {
      await api.POST('/api/v1/leave/requests/{request_id}/cancel', {
        params: { path: { request_id: request.id } },
        body: { reason },
      });
      await queryClient.invalidateQueries();
      setCancelling(false);
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span>
          {showPerson ? (
            <>
              <bdi className="font-medium">{request.person}</bdi> ·{' '}
            </>
          ) : null}
          <bdi>{locale === 'ar' ? request.type_name_ar || request.type_name_en : request.type_name_en}</bdi> ·{' '}
          {date(request.start_date)}
          {request.end_date !== request.start_date ? ` – ${date(request.end_date)}` : ''} · {days(request.units, f)}
        </span>
        <span className="flex items-center gap-2">
          <ApprovalStatus status={request.status} />
          {request.can_cancel ? (
            <Button compact onClick={() => setCancelling(true)}>
              {t('leave.cancel')}
            </Button>
          ) : null}
        </span>
      </div>
      {request.reason ? (
        <p className="text-sm text-ink-secondary">
          <bdi>{request.reason}</bdi>
        </p>
      ) : null}
      {cancelling ? (
        <Dialog open onOpenChange={(open) => !open && setCancelling(false)} title={t('leave.cancelTitle')}>
          <div className="flex flex-col gap-3">
            <TextField
              id={`cancel-${request.id}`}
              label={t('leave.cancelReason')}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            {failure ? (
              <p role="alert" className="text-danger">
                {failure}
              </p>
            ) : null}
            <div className="flex justify-end gap-2">
              <Button onClick={() => setCancelling(false)}>{t('common.cancel')}</Button>
              <Button variant="danger" onClick={() => void cancel()}>
                {t('leave.cancelConfirm')}
              </Button>
            </div>
          </div>
        </Dialog>
      ) : null}
    </li>
  );
}

export function LeavePage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const [asking, setAsking] = useState(false);
  const canRequest = can('people.leave:request');
  const canApprove = can('people.leave:approve');
  const types = $api.useQuery('get', '/api/v1/leave/types');
  const mine = $api.useQuery('get', '/api/v1/leave/requests', {}, { enabled: canRequest });
  const team = $api.useQuery('get', '/api/v1/leave/team', { params: { query: {} } }, { enabled: canApprove });
  return (
    <>
      <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('leave.title')}</h1>
        {canRequest ? (
          <Button variant="primary" onClick={() => setAsking(true)}>
            <Icon name="plus" />
            {t('leave.new')}
          </Button>
        ) : null}
      </header>
      <div className="flex flex-col gap-8">
        {canRequest ? <Balances /> : null}
        {canRequest ? (
          <section aria-labelledby="leave-mine" className="flex flex-col gap-2">
            <h2 id="leave-mine" className="text-heading-sm font-semibold">
              {t('leave.mine')}
            </h2>
            {(mine.data ?? []).length === 0 ? (
              <p className="text-ink-muted">{t('leave.noRequests')}</p>
            ) : (
              <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
                {(mine.data ?? []).map((r) => (
                  <RequestRow key={r.id} request={r} showPerson={false} />
                ))}
              </ul>
            )}
          </section>
        ) : null}
        {canApprove ? (
          <section aria-labelledby="leave-team" className="flex flex-col gap-2">
            <h2 id="leave-team" className="text-heading-sm font-semibold">
              {t('leave.team')}
            </h2>
            <p className="text-sm text-ink-muted">{t('leave.teamHelp')}</p>
            {(team.data ?? []).length === 0 ? (
              <EmptyState title={t('leave.teamEmpty')} body={t('leave.teamEmptyBody')} />
            ) : (
              <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
                {(team.data ?? []).map((r) => (
                  <RequestRow key={r.id} request={r} showPerson />
                ))}
              </ul>
            )}
          </section>
        ) : null}
      </div>
      {asking && types.data ? <RequestDialog types={types.data} onClose={() => setAsking(false)} /> : null}
    </>
  );
}
