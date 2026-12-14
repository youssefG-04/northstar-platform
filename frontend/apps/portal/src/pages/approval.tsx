/**
 * P-02: one thing to decide. The decision names the version the client looked at (N-4); asking for changes, or
 * declining, needs a comment. The action bar stays in reach at the bottom of the screen.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { Button, Dialog, ErrorState, Icon, LoadingState, TextAreaField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { useT } from '../i18n';
import { fieldCodes, ItemStatus, kindLabel, problemText } from '../shared';

type Approval = Schemas['PortalApproval'];
type Kind = Approval['item']['kind'];

function Asset({ approval }: { approval: Approval }) {
  const { t } = useT();
  const file = `/api/v1/portal/approvals/deliverable/${approval.item.id}/file`;
  return (
    <section aria-label={t('approval.asset')} className="flex flex-col gap-3">
      {approval.file_type.startsWith('image/') ? (
        <img
          src={file}
          alt={approval.file_name}
          className="max-h-[60vh] w-full rounded-lg border border-line bg-subtle object-contain"
        />
      ) : null}
      <div className="flex flex-wrap gap-3">
        {approval.file_name ? (
          <a href={file} className="inline-flex items-center gap-2 text-brand-text underline">
            <Icon name="download" /> <bdi>{approval.file_name}</bdi>
          </a>
        ) : null}
        {approval.link ? (
          <a href={approval.link} target="_blank" rel="noopener noreferrer" className="text-brand-text underline">
            {t('approval.openLink')}
          </a>
        ) : null}
      </div>
    </section>
  );
}

function Lines({ approval }: { approval: Approval }) {
  const { t, money, number, locale } = useT();
  const { item } = approval;
  return (
    <section aria-label={t('approval.lines')} className="flex flex-col gap-3">
      <ul className="divide-y divide-line rounded-lg border border-line bg-surface">
        {approval.lines.map((line, i) => (
          <li key={i} className="flex justify-between gap-3 p-3">
            <span>
              <bdi>{line.description}</bdi>{' '}
              <span className="text-sm text-ink-muted ns-tabular">× {number(Number(line.quantity))}</span>
            </span>
            <span className="ns-tabular">{money(line.total_minor, item.currency)}</span>
          </li>
        ))}
        <li className="flex justify-between gap-3 p-3 font-semibold">
          <span>{t('approval.total')}</span>
          <span className="ns-tabular">{money(item.total_minor ?? 0, item.currency)}</span>
        </li>
      </ul>
      <a
        href={`/api/v1/portal/documents/${item.kind}/${item.id}/pdf?lang=${locale}`}
        className="inline-flex items-center gap-2 text-brand-text underline"
      >
        <Icon name="download" /> {t('approval.pdf')}
      </a>
    </section>
  );
}

function Comments({ approval }: { approval: Approval }) {
  const { t, date } = useT();
  const queryClient = useQueryClient();
  const [text, setText] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const send = async (event: FormEvent) => {
    event.preventDefault();
    if (!text.trim()) return setFailure(t('form.required'));
    try {
      await api.POST('/api/v1/portal/approvals/deliverable/{item_id}/comments', {
        params: { path: { item_id: approval.item.id } },
        body: { comment: text },
      });
      setText('');
      setFailure(null);
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemText(error, t('error.title')));
    }
  };
  return (
    <section aria-labelledby="comments" className="flex flex-col gap-3">
      <h2 id="comments" className="text-heading-sm font-semibold text-ink">
        {t('approval.comments', { count: approval.comments.length })}
      </h2>
      <ul className="flex flex-col gap-2">
        {approval.comments.map((c) => (
          <li key={c.id} className={`rounded-lg border border-line p-3 ${c.from_client ? 'bg-surface' : 'bg-subtle'}`}>
            <p className="text-sm text-ink-muted">
              <bdi>{c.author_name || t('approval.agency')}</bdi> ·{' '}
              {date(c.created_at, { dateStyle: 'medium', timeStyle: 'short' })}
            </p>
            <p className="whitespace-pre-wrap text-ink">
              <bdi>{c.body}</bdi>
            </p>
          </li>
        ))}
      </ul>
      <form noValidate onSubmit={(e) => void send(e)} className="flex flex-col gap-2">
        <TextAreaField
          id="comment"
          label={t('approval.addComment')}
          value={text}
          error={failure ?? undefined}
          onChange={(e) => setText(e.target.value)}
        />
        <div>
          <Button type="submit">{t('approval.send')}</Button>
        </div>
      </form>
    </section>
  );
}

function DecideBar({ approval }: { approval: Approval }) {
  const { t } = useT();
  const queryClient = useQueryClient();
  const { item } = approval;
  const [asking, setAsking] = useState(false);
  const [comment, setComment] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const deliverable = item.kind === 'deliverable';
  const decide = async (approve: boolean) => {
    if (!approve && !comment.trim())
      return setError(t(deliverable ? 'approval.changesRequired' : 'approval.declineRequired'));
    setBusy(true);
    setFailure(null);
    try {
      await api.POST('/api/v1/portal/approvals/{kind}/{item_id}/decide', {
        params: { path: { kind: item.kind, item_id: item.id } },
        body: { version: item.version, approve, comment },
      });
      setAsking(false);
      await queryClient.invalidateQueries();
    } catch (e) {
      if (fieldCodes(e).comment) setError(t(deliverable ? 'approval.changesRequired' : 'approval.declineRequired'));
      else setFailure(problemText(e, t('error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="sticky bottom-0 -mx-4 mt-6 border-t border-line bg-surface px-4 py-3">
        {failure ? (
          <p role="alert" className="mb-2 text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={() => setAsking(true)}>
            {t(deliverable ? 'approval.requestChanges' : 'approval.decline')}
          </Button>
          <Button variant="primary" busy={busy && !asking} onClick={() => void decide(true)}>
            <Icon name="check" />
            {t(deliverable ? 'approval.approve' : 'approval.accept')}
          </Button>
        </div>
      </div>
      {asking ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setAsking(false)}
          title={t(deliverable ? 'approval.requestChanges' : 'approval.decline')}
        >
          <form
            noValidate
            className="flex flex-col gap-4"
            onSubmit={(e) => {
              e.preventDefault();
              void decide(false);
            }}
          >
            <TextAreaField
              id="decision-comment"
              label={t(deliverable ? 'approval.whatToChange' : 'approval.why')}
              required
              value={comment}
              error={error ?? undefined}
              onChange={(e) => setComment(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <Button type="button" onClick={() => setAsking(false)}>
                {t('common.cancel')}
              </Button>
              <Button type="submit" variant="primary" busy={busy}>
                {t(deliverable ? 'approval.sendChanges' : 'approval.decline')}
              </Button>
            </div>
          </form>
        </Dialog>
      ) : null}
    </>
  );
}

export function ApprovalPage() {
  const { t, date } = useT();
  const { kind, id } = useParams({ from: '/portal/approvals/$kind/$id' });
  const query = $api.useQuery('get', '/api/v1/portal/approvals/{kind}/{item_id}', {
    params: { path: { kind: kind as Kind, item_id: id } },
  });
  if (query.isPending) return <LoadingState />;
  if (!query.data) return <ErrorState message={t('approval.notFound')} />;
  const approval = query.data;
  const { item } = approval;
  return (
    <article className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <Link
          to="/approvals"
          search={{ decided: undefined }}
          className="inline-flex items-center gap-1 text-brand-text"
        >
          <Icon name="chevronPrevious" /> {t('nav.approvals')}
        </Link>
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="text-heading-md font-semibold text-ink">
            <bdi>{item.title}</bdi>
            {item.kind === 'deliverable' ? (
              <span className="text-ink-muted"> · {t('approval.version', { version: item.version })}</span>
            ) : null}
          </h1>
          <ItemStatus status={item.status} />
        </div>
        <p className="text-ink-secondary">
          {kindLabel(t, item.kind)}
          {item.number ? (
            <>
              {' · '}
              <bdi>{item.number}</bdi>
            </>
          ) : null}
          {approval.project_name ? (
            <>
              {' · '}
              <bdi>{approval.project_name}</bdi>
            </>
          ) : null}
        </p>
        <p className="text-sm text-ink-secondary">
          {approval.from_name ? t('approval.from', { name: approval.from_name }) : null}
          {item.due_on
            ? ` · ${t(item.kind === 'deliverable' ? 'item.due' : 'item.validUntil', { date: date(item.due_on) })}`
            : null}
        </p>
        {item.status !== 'open' ? (
          <p role="status" className="rounded-md border border-line bg-subtle p-3">
            {t(`approval.decided.${item.status}`, { name: approval.decided_by_name || '—' })}
          </p>
        ) : null}
      </div>
      {approval.message ? (
        <p className="whitespace-pre-wrap rounded-lg border border-line bg-surface p-4">
          <bdi>{approval.message}</bdi>
        </p>
      ) : null}
      {item.kind === 'deliverable' ? <Asset approval={approval} /> : <Lines approval={approval} />}
      {item.kind === 'deliverable' ? <Comments approval={approval} /> : null}
      {item.status === 'open' ? <DecideBar approval={approval} /> : null}
    </article>
  );
}
