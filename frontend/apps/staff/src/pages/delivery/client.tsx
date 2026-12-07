/**
 * A deliverable with the client (S1.9, FR-DEL-04): send a version approved inside the agency to the client's portal,
 * withdraw it, follow the client's decision, and the comments. Comments stay inside the agency unless their author
 * shows them to the client (N-19); what the client wrote, the client sees.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, StatusBadge, TextAreaField, TextField, type Tone } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { today } from '../time/task';
import { type Deliverable } from './shared';

type Review = Schemas['ClientReviewOut'];

const TONES: Record<Review['status'], Tone> = {
  open: 'info',
  approved: 'success',
  changes_requested: 'warning',
  withdrawn: 'neutral',
};

function RequestForm({ deliverable }: { deliverable: Deliverable }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ message: '', due_on: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const send = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await api.POST('/api/v1/deliverables/{deliverable_id}/client-reviews', {
        params: { path: { deliverable_id: deliverable.id } },
        body: {
          number: deliverable.current_version,
          message: form.message,
          ...(form.due_on ? { due_on: form.due_on } : {}),
        },
      });
      setErrors({});
      await queryClient.invalidateQueries();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <form
      onSubmit={(e) => void send(e)}
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4"
      noValidate
      aria-labelledby="send-to-client"
    >
      <h3 id="send-to-client" className="font-semibold">
        {t('clientReview.send', { n: deliverable.current_version })}
      </h3>
      <TextAreaField
        id="client-message"
        label={t('clientReview.message')}
        hint={t('clientReview.messageHint')}
        value={form.message}
        error={errors.message}
        onChange={(e) => setForm({ ...form, message: e.target.value })}
      />
      <TextField
        id="client-due"
        type="date"
        label={t('clientReview.due')}
        min={today()}
        value={form.due_on}
        error={errors.due_on}
        onChange={(e) => setForm({ ...form, due_on: e.target.value })}
      />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <Button variant="primary" type="submit" className="self-end">
        {t('clientReview.sendButton')}
      </Button>
    </form>
  );
}

function CommentForm({ deliverable }: { deliverable: Deliverable }) {
  const { t } = useI18n();
  const { can } = useAuth();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ body: '', client_visible: false });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const post = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await api.POST('/api/v1/deliverables/{deliverable_id}/comments', {
        params: { path: { deliverable_id: deliverable.id } },
        body: form,
      });
      setForm({ body: '', client_visible: false });
      setErrors({});
      await queryClient.invalidateQueries();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <form onSubmit={(e) => void post(e)} className="flex flex-col gap-2" noValidate>
      <TextAreaField
        id="deliverable-comment"
        label={t('clientReview.comment')}
        value={form.body}
        error={errors.body}
        onChange={(e) => setForm({ ...form, body: e.target.value })}
      />
      <div className="flex flex-wrap items-center justify-between gap-2">
        {can('portal.approvals:manage') ? (
          <label htmlFor="comment-visible" className="flex items-center gap-2">
            <input
              id="comment-visible"
              type="checkbox"
              checked={form.client_visible}
              onChange={(e) => setForm({ ...form, client_visible: e.target.checked })}
            />
            {t('clientReview.showClient')}
          </label>
        ) : (
          <span className="text-sm text-ink-muted">{t('clientReview.internalOnly')}</span>
        )}
        <Button type="submit">{t('clientReview.post')}</Button>
      </div>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
    </form>
  );
}

export function ClientSection({ deliverable }: { deliverable: Deliverable }) {
  const { t, date } = useI18n();
  const { can } = useAuth();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const query = $api.useQuery('get', '/api/v1/deliverables/{deliverable_id}/client', {
    params: { path: { deliverable_id: deliverable.id } },
  });
  const side = query.data;
  if (!side) return null;
  const mayComment = can('delivery.tasks:work') || can('delivery.projects:manage') || can('portal.approvals:manage');
  const withdraw = async () => {
    setFailure(null);
    try {
      await api.POST('/api/v1/deliverables/{deliverable_id}/client-reviews/withdraw', {
        params: { path: { deliverable_id: deliverable.id } },
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <section aria-labelledby="client-heading" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="client-heading" className="text-heading-sm font-semibold">
          {t('clientReview.title')}
        </h2>
        {side.can_withdraw ? <Button onClick={() => void withdraw()}>{t('clientReview.withdraw')}</Button> : null}
      </div>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {side.reviews.length ? (
        <ol className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
          {side.reviews.map((r) => (
            <li key={r.id} className="flex flex-col gap-1 py-3">
              <span className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-medium">{t('deliverables.version', { n: r.number })}</span>
                <StatusBadge tone={TONES[r.status]} label={t(`clientReview.status.${r.status}` as MessageKey)} />
              </span>
              <span className="text-sm text-ink-secondary">
                {t('clientReview.sentBy', { name: r.requested_by_name, date: date(r.requested_at) })}
                {r.due_on ? ` · ${t('clientReview.dueOn', { date: date(r.due_on) })}` : ''}
              </span>
              {r.decided_at ? (
                <span className="text-sm text-ink-secondary">
                  {t('clientReview.decidedBy', { name: r.decided_by_name, date: date(r.decided_at) })}
                </span>
              ) : null}
              {r.message ? (
                <p className="text-sm">
                  <bdi>{r.message}</bdi>
                </p>
              ) : null}
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-ink-secondary">{t('clientReview.none')}</p>
      )}
      {side.can_request ? <RequestForm key={deliverable.lock} deliverable={deliverable} /> : null}
      <h3 className="font-semibold">{t('clientReview.comments')}</h3>
      {side.comments.length ? (
        <ol className="flex flex-col gap-2">
          {side.comments.map((c) => (
            <li key={c.id} className="flex flex-col gap-1 rounded-md border border-line bg-surface p-3">
              <span className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span>
                  <bdi className="font-medium">{c.author_name}</bdi> · {date(c.created_at)} ·{' '}
                  {t('deliverables.version', { n: c.number })}
                </span>
                {c.from_client ? (
                  <StatusBadge tone="info" label={t('clientReview.fromClient')} />
                ) : c.client_visible ? (
                  <StatusBadge tone="neutral" label={t('clientReview.visible')} />
                ) : (
                  <StatusBadge tone="neutral" label={t('clientReview.internal')} />
                )}
              </span>
              <p className="whitespace-pre-line">
                <bdi>{c.body}</bdi>
              </p>
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-ink-secondary">{t('clientReview.noComments')}</p>
      )}
      {mayComment ? <CommentForm deliverable={deliverable} /> : null}
    </section>
  );
}
