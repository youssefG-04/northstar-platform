/** S-24 Proposals (S1.4): list and builder. Totals come from the server preview (L-7 warning included); edits only
 * in Draft or Returned (L-6); review by someone else; a single-use decision link for the client (L-8). */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  Dialog,
  ErrorState,
  Icon,
  LoadingState,
  NoPermissionState,
  SelectField,
  TextAreaField,
  TextField,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useEffect, useMemo, useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import {
  DocumentStatus,
  fieldErrors,
  LinesEditor,
  lockHeader,
  percent,
  toDraft,
  toPayload,
  TotalsPanel,
  useCatalogue,
  type DraftLine,
  type Proposal,
} from './shared';

const STATUSES = ['draft', 'submitted', 'returned', 'approved', 'sent', 'accepted', 'declined'] as const;
const NEW_VERSION_FROM = ['submitted', 'approved', 'sent', 'declined', 'returned'];

export function ProposalsPage() {
  const { t, locale, money, date } = useI18n();
  const [status, setStatus] = useState('');
  const query = $api.useQuery('get', '/api/v1/proposals', {
    params: { query: status ? { 'filter[status]': status } : {} },
  });
  const error: unknown = query.error;
  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('proposals.title')}</h1>
        <SelectField
          id="proposal-status"
          label={t('commercial.filter.status')}
          className="w-48"
          value={status}
          options={[
            { value: '', label: t('commercial.filter.all') },
            ...STATUSES.map((s) => ({ value: s, label: t(`commercial.status.${s}` as MessageKey) })),
          ]}
          onChange={(e) => setStatus(e.target.value)}
        />
      </header>
      <DataGrid
        label={t('proposals.title')}
        rows={query.data}
        getRowId={(p) => p.id}
        status={
          query.isPending
            ? 'loading'
            : error instanceof ProblemError && error.status === 403
              ? 'forbidden'
              : query.isError
                ? 'error'
                : 'ready'
        }
        error={{ message: problemMessage(error, t('state.error.title')) }}
        onRetry={() => void query.refetch()}
        forbiddenWho={t('clients.noPermission.who')}
        empty={<p>{t('proposals.empty')}</p>}
        columns={[
          {
            id: 'number',
            header: t('commercial.number'),
            cell: (p) => (
              <Link to="/proposals/$proposalId" params={{ proposalId: p.id }} className="font-medium text-brand-text">
                <bdi className="ns-code">{p.number}</bdi> · {t('commercial.version', { n: p.version })}
              </Link>
            ),
          },
          { id: 'title', header: t('commercial.title'), cell: (p) => <bdi>{p.title}</bdi> },
          {
            id: 'client',
            header: t('commercial.client'),
            cell: (p) => <bdi>{locale === 'ar' ? p.company_name_ar || p.company_name_en : p.company_name_en}</bdi>,
          },
          { id: 'status', header: t('commercial.status'), cell: (p) => <DocumentStatus status={p.status} /> },
          {
            id: 'total',
            header: t('commercial.total'),
            align: 'end',
            cell: (p) => <span className="ns-tabular">{money(p.total_minor, p.currency)}</span>,
          },
          { id: 'valid', header: t('proposals.validUntil'), cell: (p) => date(p.valid_until) },
        ]}
      />
    </>
  );
}

const route = getRouteApi('/app/proposals/$proposalId');

function usePreview(proposal: Proposal, lines: DraftLine[], dirty: boolean) {
  const [preview, setPreview] = useState<{ totals: (number | undefined)[]; summary: Proposal | null } | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const { t } = useI18n();
  const payload = useMemo(() => lines.map((l) => toPayload(l, proposal.currency)), [lines, proposal.currency]);
  useEffect(() => {
    if (!dirty) return;
    const timer = window.setTimeout(() => {
      api
        .POST('/api/v1/proposals/{proposal_id}/preview', {
          params: { path: { proposal_id: proposal.id } },
          body: { lines: payload },
        })
        .then(({ data }) => {
          if (!data) return;
          setErrors({});
          setPreview({
            totals: data.lines.map((l) => l.total_minor),
            summary: { ...proposal, ...data, lines: proposal.lines },
          });
        })
        .catch((error: unknown) => setErrors(fieldErrors(error, t)));
    }, 400);
    return () => window.clearTimeout(timer);
  }, [dirty, payload, proposal, t]);
  // Saved lines need no preview: the stored totals are the server's.
  return { preview: dirty ? preview : null, errors: dirty ? errors : {} };
}

function DetailsDialog({ proposal, onClose }: { proposal: Proposal; onClose: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({
    title: proposal.title,
    language: proposal.language,
    valid_until: proposal.valid_until,
    payment_terms_days: String(proposal.payment_terms_days),
    terms_en: proposal.terms_en,
    terms_ar: proposal.terms_ar,
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await api.PATCH('/api/v1/proposals/{proposal_id}', {
        params: { path: { proposal_id: proposal.id }, header: lockHeader(proposal.lock) },
        body: {
          title: form.title,
          language: form.language === 'ar' ? 'ar' : 'en',
          valid_until: form.valid_until,
          payment_terms_days: Number(form.payment_terms_days),
          terms_en: form.terms_en,
          terms_ar: form.terms_ar,
        },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('proposals.editDetails')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <TextField
          id="proposal-title"
          label={t('commercial.title')}
          value={form.title}
          error={errors.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
        />
        <SelectField
          id="proposal-language"
          label={t('proposals.language')}
          value={form.language}
          options={[
            { value: 'en', label: 'English' },
            { value: 'ar', label: 'العربية' },
          ]}
          onChange={(e) => setForm({ ...form, language: e.target.value })}
        />
        <TextField
          id="proposal-valid"
          type="date"
          label={t('proposals.validUntil')}
          value={form.valid_until}
          error={errors.valid_until}
          onChange={(e) => setForm({ ...form, valid_until: e.target.value })}
        />
        <TextField
          id="proposal-payment"
          label={t('commercial.paymentDays')}
          inputMode="numeric"
          value={form.payment_terms_days}
          error={errors.payment_terms_days}
          onChange={(e) => setForm({ ...form, payment_terms_days: e.target.value })}
        />
        <TextAreaField
          id="proposal-terms-en"
          label={t('commercial.termsEn')}
          value={form.terms_en}
          onChange={(e) => setForm({ ...form, terms_en: e.target.value })}
        />
        <TextAreaField
          id="proposal-terms-ar"
          label={t('commercial.termsAr')}
          dir="rtl"
          value={form.terms_ar}
          onChange={(e) => setForm({ ...form, terms_ar: e.target.value })}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function ReviewDialog({ proposal, onClose }: { proposal: Proposal; onClose: () => void }) {
  const f = useI18n();
  const { t } = f;
  const queryClient = useQueryClient();
  const [comment, setComment] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const decide = async (decision: 'approve' | 'return') => {
    if (decision === 'return' && !comment.trim()) {
      setFailure(t('commercial.review.commentRequired'));
      return;
    }
    try {
      await api.POST('/api/v1/proposals/{proposal_id}/review', {
        params: { path: { proposal_id: proposal.id }, header: lockHeader(proposal.lock) },
        body: { decision, comment },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('commercial.review.title')}
      description={t('proposals.review.description', { discount: percent(proposal.effective_discount_bp, f) })}
    >
      <div className="flex flex-col gap-4">
        <TextAreaField
          id="review-comment"
          label={t('commercial.review.comment')}
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={() => void decide('return')}>{t('commercial.review.return')}</Button>
          <Button variant="primary" onClick={() => void decide('approve')}>
            {t('commercial.review.approve')}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

export function SendDialog({
  title,
  onSend,
  onClose,
  withLanguage,
}: {
  title: string;
  onSend: (email: string, language: 'en' | 'ar') => Promise<void>;
  onClose: () => void;
  withLanguage?: boolean;
}) {
  const { t, locale } = useI18n();
  const [email, setEmail] = useState('');
  const [language, setLanguage] = useState<'en' | 'ar'>(locale === 'ar' ? 'ar' : 'en');
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      setFailure(t('form.invalidEmail'));
      return;
    }
    try {
      await onSend(email, language);
      onClose();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={title} description={t('commercial.send.help')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <TextField
          id="send-email"
          type="email"
          label={t('commercial.send.email')}
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
        />
        {withLanguage ? (
          <SelectField
            id="send-language"
            label={t('proposals.language')}
            value={language}
            options={[
              { value: 'en', label: 'English' },
              { value: 'ar', label: 'العربية' },
            ]}
            onChange={(e) => setLanguage(e.target.value === 'ar' ? 'ar' : 'en')}
          />
        ) : null}
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            <Icon name="upload" />
            {t('commercial.send.submit')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function AgreementDialog({
  source,
  onClose,
}: {
  source: { proposal_id: string } | { opportunity_id: string };
  onClose: () => void;
}) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const [kind, setKind] = useState<'fixed' | 'tm' | 'retainer'>('fixed');
  const [confirmed, setConfirmed] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!confirmed) {
      setFailure(t('agreements.create.confirmRequired'));
      return;
    }
    try {
      const { data } = await api.POST('/api/v1/agreements', { body: { ...source, kind, confirm_won: true } });
      if (data) await navigate({ to: '/agreements/$agreementId', params: { agreementId: data.id } });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('agreements.create.title')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <SelectField
          id="agreement-kind"
          label={t('agreements.kind')}
          value={kind}
          options={(['fixed', 'tm', 'retainer'] as const).map((k) => ({
            value: k,
            label: t(`agreements.kind.${k}` as MessageKey),
          }))}
          onChange={(e) => setKind(e.target.value as typeof kind)}
        />
        <label htmlFor="agreement-confirm" className="flex items-start gap-2">
          <input
            id="agreement-confirm"
            type="checkbox"
            className="mt-1"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
          />
          {t('agreements.create.confirm')}
        </label>
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('agreements.create.submit')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function Builder({ proposal }: { proposal: Proposal }) {
  const f = useI18n();
  const { t, locale, date } = f;
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const { services, taxCodes } = useCatalogue(proposal.legal_entity_id);
  // The page remounts the builder whenever the saved proposal changes (key = lock), so this is the saved state.
  const [lines, setLines] = useState<DraftLine[]>(() => proposal.lines.map((l) => toDraft(l, proposal.currency)));
  const [dirty, setDirty] = useState(false);
  const [dialog, setDialog] = useState<'details' | 'review' | 'send' | 'agreement' | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [saveErrors, setSaveErrors] = useState<Record<string, string>>({});
  const { preview, errors } = usePreview(proposal, lines, dirty);
  const shown = preview?.summary ?? proposal;
  const editable = proposal.can_edit;
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
    } catch (error) {
      setSaveErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const path = { proposal_id: proposal.id };
  const save = () =>
    run(() =>
      api.PUT('/api/v1/proposals/{proposal_id}/lines', {
        params: { path, header: lockHeader(proposal.lock) },
        body: { lines: lines.map((l) => toPayload(l, proposal.currency)) },
      }),
    );
  const totals = preview?.totals ?? proposal.lines.map((l) => l.total_minor);
  return (
    <>
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-heading-lg font-semibold">
              <bdi>{proposal.title}</bdi>
            </h1>
            <DocumentStatus status={proposal.status} />
          </div>
          <p className="text-ink-secondary">
            <bdi className="ns-code">{proposal.number}</bdi> · {t('commercial.version', { n: proposal.version })} ·{' '}
            <Link
              to="/clients/$companyId"
              params={{ companyId: proposal.company_id }}
              className="text-brand-text underline"
            >
              <bdi>
                {locale === 'ar' ? proposal.company_name_ar || proposal.company_name_en : proposal.company_name_en}
              </bdi>
            </Link>{' '}
            ·{' '}
            <Link
              to="/opportunities/$opportunityId"
              params={{ opportunityId: proposal.opportunity_id }}
              className="text-brand-text underline"
            >
              {t('proposals.opportunity')}
            </Link>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <a
            className="inline-flex h-10 items-center gap-2 rounded-md border border-input px-4 font-medium hover:bg-hover"
            href={`/api/v1/proposals/${proposal.id}/pdf`}
            target="_blank"
            rel="noopener"
          >
            <Icon name="download" />
            {t('commercial.pdf')}
          </a>
          {editable ? (
            <Button onClick={() => setDialog('details')}>
              <Icon name="edit" />
              {t('proposals.editDetails')}
            </Button>
          ) : null}
          {NEW_VERSION_FROM.includes(proposal.status) && proposal.status !== 'returned' ? (
            <Button
              onClick={() =>
                void run(async () => {
                  const { data } = await api.POST('/api/v1/proposals/{proposal_id}/new-version', {
                    params: { path },
                  });
                  if (data) await navigate({ to: '/proposals/$proposalId', params: { proposalId: data.id } });
                })
              }
            >
              {t('proposals.newVersion')}
            </Button>
          ) : null}
        </div>
      </header>
      {proposal.status === 'returned' && proposal.review_comment ? (
        <p role="status" className="mb-4 rounded-md border border-warning-border bg-warning-bg p-3 text-warning">
          {t('proposals.returnedWith', { comment: proposal.review_comment })}
        </p>
      ) : null}
      {proposal.status === 'accepted' || proposal.status === 'declined' ? (
        <p role="status" className="mb-4 rounded-md border border-info-border bg-info-bg p-3 text-info">
          {t(proposal.status === 'accepted' ? 'proposals.acceptedBy' : 'proposals.declinedBy', {
            name: proposal.decided_by_name,
          })}
          {proposal.decision_comment ? ` — ${proposal.decision_comment}` : ''}
        </p>
      ) : null}
      <div className="flex flex-col gap-6">
        <section
          aria-labelledby="proposal-lines"
          className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5"
        >
          <h2 id="proposal-lines" className="text-heading-sm font-semibold">
            {t('commercial.lines')}
          </h2>
          <LinesEditor
            idPrefix="line"
            lines={lines}
            onChange={(next) => {
              setLines(next);
              setDirty(true);
            }}
            currency={proposal.currency}
            services={services}
            taxCodes={taxCodes}
            totals={totals}
            errors={{ ...saveErrors, ...errors }}
            disabled={!editable}
          />
          <TotalsPanel totals={shown} currency={proposal.currency} />
          {(preview?.summary ?? proposal).needs_approval ? (
            <p role="status" className="rounded-md border border-warning-border bg-warning-bg p-3 text-warning">
              {t('proposals.needsApproval', {
                discount: percent(shown.effective_discount_bp, f),
                threshold: percent(proposal.threshold_bp, f),
              })}
            </p>
          ) : null}
          {proposal.margin_bp !== null && proposal.margin_bp !== undefined ? (
            <p className="text-ink-secondary">{t('proposals.margin', { margin: percent(proposal.margin_bp, f) })}</p>
          ) : null}
          {failure ? (
            <p role="alert" className="text-danger">
              {failure}
            </p>
          ) : null}
          <div className="flex flex-wrap justify-end gap-2">
            {editable && dirty ? (
              <Button variant="primary" onClick={() => void save()}>
                {t('commercial.lines.save')}
              </Button>
            ) : null}
            {editable && !dirty ? (
              <Button
                variant="primary"
                onClick={() =>
                  void run(() =>
                    api.POST('/api/v1/proposals/{proposal_id}/submit', {
                      params: { path, header: lockHeader(proposal.lock) },
                    }),
                  )
                }
              >
                {t('proposals.submit')}
              </Button>
            ) : null}
            {proposal.can_approve ? (
              <Button variant="primary" onClick={() => setDialog('review')}>
                {t('commercial.review.title')}
              </Button>
            ) : null}
            {proposal.status === 'approved' || proposal.status === 'sent' ? (
              <Button variant="primary" onClick={() => setDialog('send')}>
                <Icon name="upload" />
                {proposal.status === 'sent' ? t('commercial.send.again') : t('proposals.send')}
              </Button>
            ) : null}
            {proposal.status === 'accepted' ? (
              <Button variant="primary" onClick={() => setDialog('agreement')}>
                {t('agreements.create.title')}
              </Button>
            ) : null}
          </div>
        </section>
        <section
          aria-labelledby="proposal-terms"
          className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5"
        >
          <h2 id="proposal-terms" className="text-heading-sm font-semibold">
            {t('commercial.terms')}
          </h2>
          <dl className="grid gap-4 sm:grid-cols-3">
            <div>
              <dt className="text-sm text-ink-muted">{t('commercial.issued')}</dt>
              <dd>{date(proposal.issue_date)}</dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">{t('proposals.validUntil')}</dt>
              <dd>{date(proposal.valid_until)}</dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">{t('commercial.paymentDays')}</dt>
              <dd className="ns-tabular">{f.number(proposal.payment_terms_days)}</dd>
            </div>
          </dl>
          {(locale === 'ar' ? proposal.terms_ar : proposal.terms_en) ? (
            <p className="whitespace-pre-line">
              <bdi>{locale === 'ar' ? proposal.terms_ar : proposal.terms_en}</bdi>
            </p>
          ) : null}
        </section>
      </div>
      {dialog === 'details' ? <DetailsDialog proposal={proposal} onClose={() => setDialog(null)} /> : null}
      {dialog === 'review' ? <ReviewDialog proposal={proposal} onClose={() => setDialog(null)} /> : null}
      {dialog === 'send' ? (
        <SendDialog
          title={t('proposals.send')}
          onClose={() => setDialog(null)}
          onSend={async (email) => {
            await api.POST('/api/v1/proposals/{proposal_id}/send', {
              params: { path, header: lockHeader(proposal.lock) },
              body: { email },
            });
            await queryClient.invalidateQueries();
          }}
        />
      ) : null}
      {dialog === 'agreement' ? (
        <AgreementDialog source={{ proposal_id: proposal.id }} onClose={() => setDialog(null)} />
      ) : null}
    </>
  );
}

export function ProposalPage() {
  const { t } = useI18n();
  const { proposalId } = route.useParams();
  const query = $api.useQuery('get', '/api/v1/proposals/{proposal_id}', {
    params: { path: { proposal_id: proposalId } },
  });
  const back = (
    <Link to="/proposals" className="mb-4 inline-flex items-center gap-2 text-brand-text">
      <Icon name="back" />
      {t('proposals.title')}
    </Link>
  );
  const error: unknown = query.error;
  let body;
  if (query.isPending) body = <LoadingState />;
  else if (error instanceof ProblemError && (error.status === 403 || error.status === 404))
    body = <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />;
  else if (query.isError || !query.data)
    body = <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void query.refetch()} />;
  else body = <Builder key={`${query.data.id}-${query.data.lock}`} proposal={query.data} />;
  return (
    <>
      {back}
      {body}
    </>
  );
}

/** On the opportunity: its proposals, a new one (open opportunities), or an agreement (won ones, L-9). */
export function OpportunityCommercial({
  opportunityId,
  outcome,
  frozen,
}: {
  opportunityId: string;
  outcome: string;
  frozen: boolean;
}) {
  const { t, money } = useI18n();
  const navigate = useNavigate();
  const [dialog, setDialog] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const query = $api.useQuery('get', '/api/v1/proposals', {
    params: { query: { 'filter[opportunity_id]': opportunityId } },
  });
  if ((query.error as unknown) instanceof ProblemError && (query.error as unknown as ProblemError).status === 403)
    return null;
  const create = async () => {
    try {
      const { data } = await api.POST('/api/v1/proposals', { body: { opportunity_id: opportunityId } });
      if (data) await navigate({ to: '/proposals/$proposalId', params: { proposalId: data.id } });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <section
      aria-labelledby="opp-proposals"
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="opp-proposals" className="text-heading-sm font-semibold">
          {t('proposals.title')}
        </h2>
        <div className="flex gap-2">
          {outcome === 'open' ? (
            <Button onClick={() => void create()}>
              <Icon name="plus" />
              {t('proposals.new')}
            </Button>
          ) : null}
          {outcome !== 'lost' && !frozen ? (
            <Button onClick={() => setDialog(true)}>{t('agreements.create.title')}</Button>
          ) : null}
        </div>
      </div>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {(query.data ?? []).length === 0 ? (
        <p className="text-ink-muted">{t('proposals.empty')}</p>
      ) : (
        <ul className="flex flex-col gap-2">
          {(query.data ?? []).map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2">
              <Link to="/proposals/$proposalId" params={{ proposalId: p.id }} className="text-brand-text">
                <bdi className="ns-code">{p.number}</bdi> · {t('commercial.version', { n: p.version })}
              </Link>
              <span className="flex items-center gap-3">
                <span className="ns-tabular">{money(p.total_minor, p.currency)}</span>
                <DocumentStatus status={p.status} />
              </span>
            </li>
          ))}
        </ul>
      )}
      {dialog ? <AgreementDialog source={{ opportunity_id: opportunityId }} onClose={() => setDialog(false)} /> : null}
    </section>
  );
}
