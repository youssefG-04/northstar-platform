/**
 * Approvals (S1.2): one inbox for every request type the engine serves (leave, discounts, agreements, change
 * orders). The server decides who may act (SOD-1 included); the page shows what it allows.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, EmptyState, LoadingState, StatusBadge, TextAreaField, type Tone } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';

import { problemMessage } from '../../app/forms';

type Approval = Schemas['ApprovalOut'];

const TONE: Record<string, Tone> = {
  pending: 'warning',
  approved: 'success',
  rejected: 'danger',
  returned: 'warning',
  cancelled: 'neutral',
  waiting: 'neutral',
  skipped: 'neutral',
};

export function ApprovalStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return <StatusBadge tone={TONE[status] ?? 'neutral'} label={t(`approvals.status.${status}` as MessageKey)} />;
}

function Steps({ approval }: { approval: Approval }) {
  const { t, locale } = useI18n();
  return (
    <ol className="flex flex-wrap gap-2" aria-label={t('approvals.steps')}>
      {approval.steps.map((s) => (
        <li key={s.position} className="flex items-center gap-2 rounded-md border border-line px-2 py-1 text-sm">
          <span>{t('approvals.step', { n: s.position + 1 })}</span>
          <ApprovalStatus status={s.status} />
          {s.decided_by ? <bdi className="text-ink-muted">{s.decided_by}</bdi> : null}
          {!s.decided_by && s.approvers.length ? (
            <bdi className="text-ink-muted">{s.approvers.slice(0, 2).join(locale === 'ar' ? '، ' : ', ')}</bdi>
          ) : null}
        </li>
      ))}
    </ol>
  );
}

function Card({ approval, decide }: { approval: Approval; decide: boolean }) {
  const { t, locale, date } = useI18n();
  const queryClient = useQueryClient();
  const [comment, setComment] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const title = locale === 'ar' ? approval.title_ar : approval.title_en;
  const act = async (decision: 'approve' | 'reject' | 'return') => {
    if (approval.comment_required.includes(decision) && !comment.trim()) {
      setFailure(t('approvals.commentRequired'));
      return;
    }
    setFailure(null);
    try {
      await api.POST('/api/v1/approvals/{request_id}/decide', {
        params: { path: { request_id: approval.id } },
        body: { decision, comment },
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <li className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="text-sm text-ink-muted">
            {title} · <bdi>{approval.requester}</bdi> · {date(approval.created_at)}
          </p>
          {/* The subject's own page, as the server names it (leave, proposal, agreement...). */}
          <Link to={approval.link as never} className="font-medium text-brand-text underline">
            <bdi>{locale === 'ar' ? approval.summary_ar : approval.summary}</bdi>
          </Link>
        </div>
        <ApprovalStatus status={approval.status} />
      </div>
      <Steps approval={approval} />
      {approval.steps
        .filter((s) => s.comment)
        .map((s) => (
          <p key={s.position} className="text-sm text-ink-secondary">
            <bdi>{s.decided_by}</bdi>: <bdi>{s.comment}</bdi>
          </p>
        ))}
      {decide && approval.can_decide ? (
        <div className="flex flex-col gap-2">
          <TextAreaField
            id={`comment-${approval.id}`}
            label={t('approvals.comment')}
            value={comment}
            onChange={(e) => setComment(e.target.value)}
          />
          {failure ? (
            <p role="alert" className="text-danger">
              {failure}
            </p>
          ) : null}
          <div className="flex flex-wrap justify-end gap-2">
            {approval.decisions
              .filter((d) => d !== 'approve')
              .map((d) => (
                <Button key={d} onClick={() => void act(d as 'reject' | 'return')}>
                  {t(`approvals.decision.${d}` as MessageKey)}
                </Button>
              ))}
            <Button variant="primary" onClick={() => void act('approve')}>
              {t('approvals.decision.approve')}
            </Button>
          </div>
        </div>
      ) : null}
    </li>
  );
}

export function ApprovalsPage() {
  const { t } = useI18n();
  const [tab, setTab] = useState<'inbox' | 'mine'>('inbox');
  const inbox = $api.useQuery('get', '/api/v1/approvals/inbox');
  const mine = $api.useQuery('get', '/api/v1/approvals/mine');
  const query = tab === 'inbox' ? inbox : mine;
  return (
    <>
      <h1 className="mb-4 text-heading-lg font-semibold">{t('approvals.title')}</h1>
      <div role="tablist" aria-label={t('approvals.title')} className="mb-4 flex gap-2">
        {(['inbox', 'mine'] as const).map((key) => (
          <Button
            key={key}
            role="tab"
            aria-selected={tab === key}
            variant={tab === key ? 'primary' : 'secondary'}
            onClick={() => setTab(key)}
          >
            {t(`approvals.tab.${key}` as MessageKey)}
            {key === 'inbox' && inbox.data?.length ? ` (${inbox.data.length})` : ''}
          </Button>
        ))}
      </div>
      <div role="tabpanel">
        {query.isPending ? (
          <LoadingState />
        ) : query.isError ? (
          <p role="alert" className="text-danger">
            {problemMessage(query.error, t('state.error.title'))}
          </p>
        ) : (query.data ?? []).length === 0 ? (
          <EmptyState
            title={t(tab === 'inbox' ? 'approvals.empty.inbox' : 'approvals.empty.mine')}
            body={t('approvals.empty.body')}
          />
        ) : (
          <ul className="flex flex-col gap-3">
            {(query.data ?? []).map((a) => (
              <Card key={a.id} approval={a} decide={tab === 'inbox'} />
            ))}
          </ul>
        )}
      </div>
    </>
  );
}
