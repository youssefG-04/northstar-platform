/** Agreements (S1.4): list, record with versions, billing schedule and retainer terms (L-10), and change orders that
 * create new versions after internal and client approval (SOD-5). */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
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
import { getRouteApi, Link } from '@tanstack/react-router';
import { useMemo, useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { toMajor, toMinor } from '../pipeline/shared';
import { SendDialog } from './proposals';
import {
  DocumentStatus,
  fieldErrors,
  LinesEditor,
  lockHeader,
  quantity,
  serviceName,
  toDraft,
  toPayload,
  TotalsPanel,
  useCatalogue,
  type Agreement,
  type ChangeOrder,
  type DraftLine,
} from './shared';

type Version = Schemas['VersionOut'];

export function AgreementsPage() {
  const { t, locale, money, date } = useI18n();
  const query = $api.useQuery('get', '/api/v1/agreements', { params: { query: {} } });
  const error: unknown = query.error;
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('agreements.title')}</h1>
      <DataGrid
        label={t('agreements.title')}
        rows={query.data}
        getRowId={(a) => a.id}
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
        empty={<p>{t('agreements.empty')}</p>}
        columns={[
          {
            id: 'number',
            header: t('commercial.number'),
            cell: (a) => (
              <Link
                to="/agreements/$agreementId"
                params={{ agreementId: a.id }}
                className="font-medium text-brand-text"
              >
                <bdi className="ns-code">{a.number}</bdi>
              </Link>
            ),
          },
          { id: 'name', header: t('commercial.title'), cell: (a) => <bdi>{a.name}</bdi> },
          {
            id: 'client',
            header: t('commercial.client'),
            cell: (a) => <bdi>{locale === 'ar' ? a.company_name_ar || a.company_name_en : a.company_name_en}</bdi>,
          },
          { id: 'kind', header: t('agreements.kind'), cell: (a) => t(`agreements.kind.${a.kind}` as MessageKey) },
          { id: 'status', header: t('commercial.status'), cell: (a) => <DocumentStatus status={a.status} /> },
          {
            id: 'total',
            header: t('commercial.total'),
            align: 'end',
            cell: (a) => <span className="ns-tabular">{money(a.total_minor, a.currency)}</span>,
          },
          {
            id: 'term',
            header: t('agreements.term'),
            cell: (a) => (a.end_date ? `${date(a.start_date)} – ${date(a.end_date)}` : date(a.start_date)),
          },
        ]}
      />
    </>
  );
}

interface BillingDraft {
  key: string;
  due_date: string;
  description: string;
  amount: string;
}

let billingCounter = 0;

function TermsEditor({ agreement, version }: { agreement: Agreement; version: Version }) {
  const f = useI18n();
  const { t } = f;
  const queryClient = useQueryClient();
  const { services, taxCodes } = useCatalogue(agreement.legal_entity_id);
  const initial = useMemo(
    () => ({
      start_date: version.start_date,
      end_date: version.end_date ?? '',
      payment_terms_days: String(version.payment_terms_days),
      renewal_notice_days: String(version.renewal_notice_days),
      auto_renew: version.auto_renew,
      terms_en: version.terms_en,
      terms_ar: version.terms_ar,
      retainer_fee: version.retainer_fee_minor == null ? '' : toMajor(version.retainer_fee_minor, agreement.currency),
      rollover_rule: version.rollover_rule,
      rollover_cap: version.rollover_cap == null ? '' : String(Number(version.rollover_cap)),
      overage_rate: version.overage_rate_minor == null ? '' : toMajor(version.overage_rate_minor, agreement.currency),
    }),
    [version, agreement.currency],
  );
  // Remounted when the agreement changes (key = lock), so the initial state is the saved state.
  const [form, setForm] = useState(initial);
  const [lines, setLines] = useState<DraftLine[]>(() =>
    version.lines.map((l) => toDraft({ ...l, list_price_minor: null }, agreement.currency)),
  );
  const [billing, setBilling] = useState<BillingDraft[]>(() =>
    version.billing.map((b) => ({
      key: `b-${++billingCounter}`,
      due_date: b.due_date,
      description: b.description ?? '',
      amount: toMajor(b.amount_minor, agreement.currency),
    })),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const retainer = agreement.kind === 'retainer';
  const money = (text: string) => (text.trim() ? toMinor(text, agreement.currency) : null);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await api.PATCH('/api/v1/agreements/{agreement_id}', {
        params: { path: { agreement_id: agreement.id }, header: lockHeader(agreement.lock) },
        body: {
          start_date: form.start_date,
          end_date: form.end_date || null,
          payment_terms_days: Number(form.payment_terms_days),
          renewal_notice_days: Number(form.renewal_notice_days),
          auto_renew: form.auto_renew,
          terms_en: form.terms_en,
          terms_ar: form.terms_ar,
          ...(retainer
            ? {
                retainer_fee_minor: money(form.retainer_fee),
                rollover_rule: form.rollover_rule as 'none' | 'full' | 'cap',
                rollover_cap: form.rollover_cap ? form.rollover_cap : null,
                overage_rate_minor: money(form.overage_rate),
              }
            : {}),
          lines: lines.map((l) => toPayload(l, agreement.currency)),
          billing: billing.map((b) => ({
            due_date: b.due_date,
            description: b.description,
            amount_minor: toMinor(b.amount, agreement.currency) ?? -1,
          })),
        },
      });
      setErrors({});
      await queryClient.invalidateQueries();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const billed = billing.reduce((sum, b) => sum + (toMinor(b.amount, agreement.currency) ?? 0), 0);
  return (
    <form onSubmit={(e) => void save(e)} className="flex flex-col gap-5" noValidate>
      <div className="grid gap-4 sm:grid-cols-3">
        <TextField
          id="agreement-start"
          type="date"
          label={t('agreements.start')}
          value={form.start_date}
          error={errors.start_date}
          onChange={(e) => setForm({ ...form, start_date: e.target.value })}
        />
        <TextField
          id="agreement-end"
          type="date"
          label={t('agreements.end')}
          value={form.end_date}
          error={errors.end_date}
          onChange={(e) => setForm({ ...form, end_date: e.target.value })}
        />
        <TextField
          id="agreement-payment"
          inputMode="numeric"
          label={t('commercial.paymentDays')}
          value={form.payment_terms_days}
          error={errors.payment_terms_days}
          onChange={(e) => setForm({ ...form, payment_terms_days: e.target.value })}
        />
        <TextField
          id="agreement-notice"
          inputMode="numeric"
          label={t('agreements.renewalNotice')}
          value={form.renewal_notice_days}
          error={errors.renewal_notice_days}
          onChange={(e) => setForm({ ...form, renewal_notice_days: e.target.value })}
        />
        <label htmlFor="agreement-renew" className="flex items-center gap-2 self-end pb-2">
          <input
            id="agreement-renew"
            type="checkbox"
            checked={form.auto_renew}
            onChange={(e) => setForm({ ...form, auto_renew: e.target.checked })}
          />
          {t('agreements.autoRenew')}
        </label>
      </div>
      {retainer ? (
        <fieldset className="grid gap-4 rounded-md border border-line p-4 sm:grid-cols-4">
          <legend className="px-1 font-semibold">{t('agreements.retainer')}</legend>
          <TextField
            id="retainer-fee"
            inputMode="decimal"
            label={t('agreements.retainerFee', { currency: agreement.currency })}
            value={form.retainer_fee}
            error={errors.retainer_fee_minor}
            onChange={(e) => setForm({ ...form, retainer_fee: e.target.value })}
          />
          <SelectField
            id="retainer-rollover"
            label={t('agreements.rollover')}
            value={form.rollover_rule}
            options={(['none', 'full', 'cap'] as const).map((r) => ({
              value: r,
              label: t(`agreements.rollover.${r}` as MessageKey),
            }))}
            onChange={(e) => setForm({ ...form, rollover_rule: e.target.value })}
          />
          <TextField
            id="retainer-cap"
            inputMode="decimal"
            label={t('agreements.rolloverCap')}
            value={form.rollover_cap}
            disabled={form.rollover_rule !== 'cap'}
            error={errors.rollover_cap}
            onChange={(e) => setForm({ ...form, rollover_cap: e.target.value })}
          />
          <TextField
            id="retainer-overage"
            inputMode="decimal"
            label={t('agreements.overageRate', { currency: agreement.currency })}
            value={form.overage_rate}
            error={errors.overage_rate_minor}
            onChange={(e) => setForm({ ...form, overage_rate: e.target.value })}
          />
          <p className="text-sm text-ink-muted sm:col-span-4">{t('agreements.overageHelp')}</p>
        </fieldset>
      ) : null}
      <section aria-labelledby="agreement-lines-heading" className="flex flex-col gap-3">
        <h3 id="agreement-lines-heading" className="font-semibold">
          {t('commercial.lines')}
        </h3>
        <LinesEditor
          idPrefix="agreement-line"
          lines={lines}
          onChange={setLines}
          currency={agreement.currency}
          services={services}
          taxCodes={taxCodes}
          errors={errors}
          allowance={retainer}
        />
      </section>
      <section aria-labelledby="agreement-billing-heading" className="flex flex-col gap-3">
        <h3 id="agreement-billing-heading" className="font-semibold">
          {t('agreements.billing')}
        </h3>
        <p className="text-sm text-ink-muted">{t(`agreements.billingHelp.${agreement.kind}` as MessageKey)}</p>
        {errors.billing ? (
          <p role="alert" className="text-danger">
            {errors.billing}
          </p>
        ) : null}
        <ol className="flex flex-col gap-2">
          {billing.map((b, index) => (
            <li
              key={b.key}
              className="grid gap-3 rounded-md border border-line p-3 sm:grid-cols-[10rem_1fr_10rem_auto]"
            >
              <TextField
                id={`billing-${index}-date`}
                type="date"
                label={t('agreements.billing.due')}
                value={b.due_date}
                onChange={(e) =>
                  setBilling(billing.map((x, i) => (i === index ? { ...x, due_date: e.target.value } : x)))
                }
              />
              <TextField
                id={`billing-${index}-description`}
                label={t('agreements.billing.description')}
                value={b.description}
                onChange={(e) =>
                  setBilling(billing.map((x, i) => (i === index ? { ...x, description: e.target.value } : x)))
                }
              />
              <TextField
                id={`billing-${index}-amount`}
                inputMode="decimal"
                label={t('agreements.billing.amount', { currency: agreement.currency })}
                value={b.amount}
                error={errors[`billing[${index}]`]}
                onChange={(e) =>
                  setBilling(billing.map((x, i) => (i === index ? { ...x, amount: e.target.value } : x)))
                }
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('agreements.billing.remove', { n: index + 1 })}
                onClick={() => setBilling(billing.filter((_, i) => i !== index))}
              >
                <Icon name="close" />
              </Button>
            </li>
          ))}
        </ol>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Button
            onClick={() =>
              setBilling([
                ...billing,
                { key: `b-${++billingCounter}`, due_date: form.start_date, description: '', amount: '' },
              ])
            }
          >
            <Icon name="plus" />
            {t('agreements.billing.add')}
          </Button>
          <p className="ns-tabular text-ink-secondary">
            {t('agreements.billing.scheduled', { amount: f.money(billed, agreement.currency) })}
          </p>
        </div>
      </section>
      <TextAreaField
        id="agreement-terms-en"
        label={t('commercial.termsEn')}
        value={form.terms_en}
        onChange={(e) => setForm({ ...form, terms_en: e.target.value })}
      />
      <TextAreaField
        id="agreement-terms-ar"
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
      <Button variant="primary" type="submit" className="self-end">
        {t('common.save')}
      </Button>
    </form>
  );
}

function VersionView({ agreement, version }: { agreement: Agreement; version: Version }) {
  const f = useI18n();
  const { t, locale, money, date } = f;
  const { services } = useCatalogue(agreement.legal_entity_id);
  const name = (serviceId: string | null | undefined, en: string, ar: string) => {
    const text = locale === 'ar' ? ar || en : en || ar;
    const service = services.find((s) => s.id === serviceId);
    return text || (service ? serviceName(service, locale) : '');
  };
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid gap-4 sm:grid-cols-4">
        <div>
          <dt className="text-sm text-ink-muted">{t('agreements.start')}</dt>
          <dd>{date(version.start_date)}</dd>
        </div>
        <div>
          <dt className="text-sm text-ink-muted">{t('agreements.end')}</dt>
          <dd>{version.end_date ? date(version.end_date) : t('agreements.openEnded')}</dd>
        </div>
        <div>
          <dt className="text-sm text-ink-muted">{t('commercial.paymentDays')}</dt>
          <dd className="ns-tabular">{f.number(version.payment_terms_days)}</dd>
        </div>
        <div>
          <dt className="text-sm text-ink-muted">{t('agreements.approvedBy')}</dt>
          <dd>{version.approved_by_name ? <bdi>{version.approved_by_name}</bdi> : '—'}</dd>
        </div>
        {agreement.kind === 'retainer' ? (
          <>
            <div>
              <dt className="text-sm text-ink-muted">
                {t('agreements.retainerFee', { currency: agreement.currency })}
              </dt>
              <dd className="ns-tabular">
                {version.retainer_fee_minor == null ? '—' : money(version.retainer_fee_minor, agreement.currency)}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">{t('agreements.rollover')}</dt>
              <dd>
                {t(`agreements.rollover.${version.rollover_rule}` as MessageKey)}
                {version.rollover_rule === 'cap' && version.rollover_cap != null
                  ? ` (${quantity(version.rollover_cap, f)})`
                  : ''}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">
                {t('agreements.overageRate', { currency: agreement.currency })}
              </dt>
              <dd className="ns-tabular">
                {version.overage_rate_minor == null
                  ? t('agreements.noOverage')
                  : money(version.overage_rate_minor, agreement.currency)}
              </dd>
            </div>
          </>
        ) : null}
      </dl>
      <table className="w-full text-start">
        <caption className="sr-only">{t('commercial.lines')}</caption>
        <thead>
          <tr className="border-b border-line text-sm text-ink-muted">
            <th scope="col" className="py-2 text-start font-medium">
              {t('commercial.lines.service')}
            </th>
            <th scope="col" className="py-2 text-end font-medium">
              {t('commercial.lines.quantity')}
            </th>
            <th scope="col" className="py-2 text-end font-medium">
              {t('commercial.lines.total')}
            </th>
          </tr>
        </thead>
        <tbody>
          {version.lines.map((l, i) => (
            <tr key={i} className="border-b border-line">
              <td className="py-2">
                <bdi>{name(l.service_id, l.description_en, l.description_ar)}</bdi>
                {l.allowance && agreement.kind === 'retainer' ? (
                  <span className="ms-2 text-sm text-ink-muted">{t('agreements.allowance')}</span>
                ) : null}
              </td>
              <td className="ns-tabular py-2 text-end">
                {quantity(l.quantity, f)} {t(`commercial.unit.${l.unit}` as MessageKey)}
              </td>
              <td className="ns-tabular py-2 text-end">{money(l.total_minor, agreement.currency)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <TotalsPanel totals={version} currency={agreement.currency} />
      {version.billing.length ? (
        <div>
          <h3 className="mb-2 font-semibold">{t('agreements.billing')}</h3>
          <ul className="flex flex-col gap-1">
            {version.billing.map((b, i) => (
              <li key={i} className="flex justify-between gap-4">
                <span>
                  {date(b.due_date)} · <bdi>{b.description}</bdi>
                </span>
                <span className="ns-tabular">{money(b.amount_minor, agreement.currency)}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function ReviewAgreementDialog({ agreement, onClose }: { agreement: Agreement; onClose: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [comment, setComment] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const decide = async (decision: 'approve' | 'return') => {
    if (decision === 'return' && !comment.trim()) {
      setFailure(t('commercial.review.commentRequired'));
      return;
    }
    try {
      await api.POST('/api/v1/agreements/{agreement_id}/review', {
        params: { path: { agreement_id: agreement.id }, header: lockHeader(agreement.lock) },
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
      description={t('agreements.review.description')}
    >
      <div className="flex flex-col gap-4">
        <TextAreaField
          id="agreement-review-comment"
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

const route = getRouteApi('/app/agreements/$agreementId');

export function AgreementPage() {
  const { t, locale } = useI18n();
  const { agreementId } = route.useParams();
  const queryClient = useQueryClient();
  const [reviewing, setReviewing] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const query = $api.useQuery('get', '/api/v1/agreements/{agreement_id}', {
    params: { path: { agreement_id: agreementId } },
  });
  const back = (
    <Link to="/agreements" className="mb-4 inline-flex items-center gap-2 text-brand-text">
      <Icon name="back" />
      {t('agreements.title')}
    </Link>
  );
  const error: unknown = query.error;
  if (query.isPending)
    return (
      <>
        {back}
        <LoadingState />
      </>
    );
  if (error instanceof ProblemError && (error.status === 403 || error.status === 404))
    return (
      <>
        {back}
        <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />
      </>
    );
  if (query.isError || !query.data)
    return (
      <>
        {back}
        <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void query.refetch()} />
      </>
    );
  const a = query.data;
  const current = a.versions.find((v) => v.number === a.current_version) ?? a.versions[0];
  const history = a.versions.filter((v) => v.number !== a.current_version);
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
    } catch (err) {
      setFailure(problemMessage(err, t('state.error.title')));
    }
  };
  const path = { agreement_id: a.id };
  return (
    <>
      {back}
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-heading-lg font-semibold">
              <bdi>{a.name}</bdi>
            </h1>
            <DocumentStatus status={a.status} />
          </div>
          <p className="text-ink-secondary">
            <bdi className="ns-code">{a.number}</bdi> · {t(`agreements.kind.${a.kind}` as MessageKey)} ·{' '}
            {t('commercial.version', { n: a.current_version })} ·{' '}
            <Link to="/clients/$companyId" params={{ companyId: a.company_id }} className="text-brand-text underline">
              <bdi>{locale === 'ar' ? a.company_name_ar || a.company_name_en : a.company_name_en}</bdi>
            </Link>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          {a.can_edit ? (
            <Button
              variant="primary"
              onClick={() =>
                void run(() =>
                  api.POST('/api/v1/agreements/{agreement_id}/submit', {
                    params: { path, header: lockHeader(a.lock) },
                  }),
                )
              }
            >
              {t('agreements.submit')}
            </Button>
          ) : null}
          {a.can_approve ? (
            <Button variant="primary" onClick={() => setReviewing(true)}>
              {t('commercial.review.title')}
            </Button>
          ) : null}
          {a.can_activate ? (
            <Button
              variant="primary"
              onClick={() =>
                void run(() =>
                  api.POST('/api/v1/agreements/{agreement_id}/activate', {
                    params: { path, header: lockHeader(a.lock) },
                  }),
                )
              }
            >
              {t('agreements.activate')}
            </Button>
          ) : null}
        </div>
      </header>
      {failure ? (
        <p role="alert" className="mb-4 text-danger">
          {failure}
        </p>
      ) : null}
      {current && current.status !== 'draft' ? (
        <p role="status" className="mb-4 rounded-md border border-info-border bg-info-bg p-3 text-info">
          {current.status === 'submitted' ? t('agreements.awaitingApproval') : t('agreements.frozen')}
        </p>
      ) : null}
      <div className="flex flex-col gap-6">
        <section
          aria-labelledby="agreement-terms"
          className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5"
        >
          <h2 id="agreement-terms" className="text-heading-sm font-semibold">
            {t('agreements.currentTerms', { n: a.current_version })}
          </h2>
          {current ? (
            a.can_edit ? (
              <TermsEditor key={a.lock} agreement={a} version={current} />
            ) : (
              <VersionView agreement={a} version={current} />
            )
          ) : null}
        </section>
        <ChangeOrdersPanel agreement={a} />
        {history.length ? (
          <section
            aria-labelledby="agreement-history"
            className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5"
          >
            <h2 id="agreement-history" className="text-heading-sm font-semibold">
              {t('agreements.history')}
            </h2>
            {history.map((v) => (
              <details key={v.number} className="rounded-md border border-line p-3">
                <summary className="cursor-pointer font-medium">
                  {t('commercial.version', { n: v.number })} · <DocumentStatus status={v.status} />
                </summary>
                <div className="mt-3">
                  <VersionView agreement={a} version={v} />
                </div>
              </details>
            ))}
          </section>
        ) : null}
      </div>
      {reviewing ? <ReviewAgreementDialog agreement={a} onClose={() => setReviewing(false)} /> : null}
    </>
  );
}

interface ChangeDraft {
  key: string;
  service_id: string;
  description: string;
  unit: string;
  quantity: string;
  price: string;
}

function ChangeOrderCard({ agreement, change }: { agreement: Agreement; change: ChangeOrder }) {
  const f = useI18n();
  const { t, locale, money, date } = f;
  const queryClient = useQueryClient();
  const { services } = useCatalogue(agreement.legal_entity_id);
  const [lines, setLines] = useState<ChangeDraft[]>(() =>
    change.lines.map((l, i) => ({
      key: `${change.id}-${i}`,
      service_id: l.service_id ?? '',
      description: locale === 'ar' ? l.description_ar || l.description_en : l.description_en || l.description_ar,
      unit: l.unit,
      quantity: String(Number(l.quantity_delta)),
      price: l.service_id ? '' : toMajor(l.unit_price_minor, agreement.currency),
    })),
  );
  const [billingDate, setBillingDate] = useState(change.billing_date ?? '');
  const [dialog, setDialog] = useState<'review' | 'send' | null>(null);
  const [comment, setComment] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const path = { change_order_id: change.id };
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
      setDialog(null);
    } catch (err) {
      setFailure(problemMessage(err, t('state.error.title')));
    }
  };
  const editable = change.can_edit;
  return (
    <li className="flex flex-col gap-3 rounded-md border border-line p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-medium">
          <bdi className="ns-code">{change.number}</bdi> · <bdi>{change.title}</bdi>
        </p>
        <span className="flex items-center gap-3">
          <span className="ns-tabular">{money(change.delta_total_minor, agreement.currency)}</span>
          <DocumentStatus status={change.status} />
        </span>
      </div>
      {change.reason ? <p className="text-ink-secondary">{change.reason}</p> : null}
      {editable ? (
        <div className="flex flex-col gap-3">
          {lines.map((l, index) => (
            <div key={l.key} className="grid gap-3 sm:grid-cols-[1fr_8rem_10rem_auto]">
              <SelectField
                id={`co-${change.id}-${index}-service`}
                label={t('commercial.lines.service')}
                value={l.service_id}
                options={[
                  { value: '', label: t('commercial.lines.custom') },
                  ...services.map((s) => ({ value: s.id, label: serviceName(s, locale) })),
                ]}
                onChange={(e) => {
                  const chosen = services.find((s) => s.id === e.target.value);
                  setLines(
                    lines.map((x, i) =>
                      i === index ? { ...x, service_id: e.target.value, unit: chosen?.unit ?? x.unit } : x,
                    ),
                  );
                }}
              />
              <TextField
                id={`co-${change.id}-${index}-quantity`}
                label={t('changeOrders.delta')}
                inputMode="decimal"
                value={l.quantity}
                onChange={(e) => setLines(lines.map((x, i) => (i === index ? { ...x, quantity: e.target.value } : x)))}
              />
              <TextField
                id={`co-${change.id}-${index}-price`}
                label={t('commercial.lines.price', { currency: agreement.currency })}
                inputMode="decimal"
                value={l.price}
                placeholder={l.service_id ? t('commercial.lines.listPrice') : ''}
                onChange={(e) => setLines(lines.map((x, i) => (i === index ? { ...x, price: e.target.value } : x)))}
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('commercial.lines.remove', { n: index + 1 })}
                onClick={() => setLines(lines.filter((_, i) => i !== index))}
              >
                <Icon name="close" />
              </Button>
            </div>
          ))}
          <div className="flex flex-wrap items-end gap-3">
            <Button
              onClick={() =>
                setLines([
                  ...lines,
                  {
                    key: `${change.id}-n${lines.length}`,
                    service_id: '',
                    description: '',
                    unit: 'hour',
                    quantity: '1',
                    price: '',
                  },
                ])
              }
            >
              <Icon name="plus" />
              {t('commercial.lines.add')}
            </Button>
            <TextField
              id={`co-${change.id}-billing`}
              type="date"
              label={t('changeOrders.billingDate')}
              value={billingDate}
              onChange={(e) => setBillingDate(e.target.value)}
            />
          </div>
        </div>
      ) : (
        <ul className="flex flex-col gap-1 text-ink-secondary">
          {change.lines.map((l, i) => (
            <li key={i} className="flex justify-between gap-4">
              <bdi>
                {(locale === 'ar' ? l.description_ar || l.description_en : l.description_en || l.description_ar) ||
                  serviceName(services.find((s) => s.id === l.service_id) ?? { name_en: '', name_ar: '' }, locale)}
              </bdi>
              <span className="ns-tabular">
                {Number(l.quantity_delta) > 0 ? '+' : ''}
                {quantity(l.quantity_delta, f)} · {money(l.amount_minor, agreement.currency)}
              </span>
            </li>
          ))}
          {change.billing_date ? <li>{t('changeOrders.billedOn', { date: date(change.billing_date) })}</li> : null}
        </ul>
      )}
      {change.review_comment ? (
        <p className="text-sm text-ink-secondary">{t('changeOrders.comment', { comment: change.review_comment })}</p>
      ) : null}
      {change.decided_by_name ? (
        <p className="text-sm text-ink-secondary">{t('changeOrders.decidedBy', { name: change.decided_by_name })}</p>
      ) : null}
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        <Button asChild>
          <a
            href={`/api/v1/change-orders/${change.id}/pdf?lang=${locale === 'ar' ? 'ar' : 'en'}`}
            target="_blank"
            rel="noopener"
          >
            <Icon name="download" />
            {t('commercial.pdf')}
          </a>
        </Button>
        {editable ? (
          <>
            <Button
              onClick={() =>
                void run(() =>
                  api.PUT('/api/v1/change-orders/{change_order_id}/lines', {
                    params: { path, header: lockHeader(change.lock) },
                    body: {
                      billing_date: billingDate || null,
                      lines: lines.map((l) => {
                        const price = l.price.trim() ? toMinor(l.price, agreement.currency) : null;
                        return {
                          ...(l.service_id ? { service_id: l.service_id } : { unit: l.unit as 'hour' }),
                          ...(l.description ? { description_en: l.description } : {}),
                          quantity_delta: l.quantity.replace('٫', '.'),
                          ...(price !== null ? { unit_price_minor: price } : {}),
                        };
                      }),
                    },
                  }),
                )
              }
            >
              {t('commercial.lines.save')}
            </Button>
            <Button
              variant="primary"
              onClick={() =>
                void run(() =>
                  api.POST('/api/v1/change-orders/{change_order_id}/submit', {
                    params: { path, header: lockHeader(change.lock) },
                  }),
                )
              }
            >
              {t('agreements.submit')}
            </Button>
          </>
        ) : null}
        {change.can_approve ? (
          <Button variant="primary" onClick={() => setDialog('review')}>
            {t('commercial.review.title')}
          </Button>
        ) : null}
        {change.status === 'approved' || change.status === 'sent' ? (
          <Button onClick={() => setDialog('send')}>
            <Icon name="upload" />
            {change.status === 'sent' ? t('commercial.send.again') : t('changeOrders.send')}
          </Button>
        ) : null}
        {change.status === 'client_approved' ? (
          <Button
            variant="primary"
            onClick={() =>
              void run(() =>
                api.POST('/api/v1/change-orders/{change_order_id}/apply', {
                  params: { path, header: lockHeader(change.lock) },
                }),
              )
            }
          >
            {t('changeOrders.apply')}
          </Button>
        ) : null}
      </div>
      {dialog === 'review' ? (
        <Dialog open onOpenChange={(open) => !open && setDialog(null)} title={t('commercial.review.title')}>
          <div className="flex flex-col gap-4">
            <TextAreaField
              id={`co-${change.id}-comment`}
              label={t('commercial.review.comment')}
              value={comment}
              onChange={(e) => setComment(e.target.value)}
            />
            {failure ? (
              <p role="alert" className="text-danger">
                {failure}
              </p>
            ) : null}
            <div className="flex justify-end gap-2">
              <Button
                onClick={() =>
                  void run(() =>
                    api.POST('/api/v1/change-orders/{change_order_id}/review', {
                      params: { path, header: lockHeader(change.lock) },
                      body: { decision: 'reject', comment },
                    }),
                  )
                }
              >
                {t('changeOrders.reject')}
              </Button>
              <Button
                variant="primary"
                onClick={() =>
                  void run(() =>
                    api.POST('/api/v1/change-orders/{change_order_id}/review', {
                      params: { path, header: lockHeader(change.lock) },
                      body: { decision: 'approve', comment },
                    }),
                  )
                }
              >
                {t('commercial.review.approve')}
              </Button>
            </div>
          </div>
        </Dialog>
      ) : null}
      {dialog === 'send' ? (
        <SendDialog
          title={t('changeOrders.send')}
          withLanguage
          onClose={() => setDialog(null)}
          onSend={async (email, language) => {
            await api.POST('/api/v1/change-orders/{change_order_id}/send', {
              params: { path, header: lockHeader(change.lock) },
              body: { email, language },
            });
            await queryClient.invalidateQueries();
          }}
        />
      ) : null}
    </li>
  );
}

function ChangeOrdersPanel({ agreement }: { agreement: Agreement }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const query = $api.useQuery('get', '/api/v1/agreements/{agreement_id}/change-orders', {
    params: { path: { agreement_id: agreement.id } },
  });
  const [creating, setCreating] = useState(false);
  const [title, setTitle] = useState('');
  const [reason, setReason] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  if ((query.error as unknown) instanceof ProblemError && (query.error as unknown as ProblemError).status === 403)
    return null;
  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim()) {
      setFailure(t('form.required'));
      return;
    }
    try {
      await api.POST('/api/v1/agreements/{agreement_id}/change-orders', {
        params: { path: { agreement_id: agreement.id } },
        body: { title, reason },
      });
      await queryClient.invalidateQueries();
      setCreating(false);
      setTitle('');
      setReason('');
    } catch (err) {
      setFailure(problemMessage(err, t('state.error.title')));
    }
  };
  return (
    <section
      aria-labelledby="change-orders"
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="change-orders" className="text-heading-sm font-semibold">
          {t('changeOrders.title')}
        </h2>
        {agreement.can_change ? (
          <Button onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('changeOrders.new')}
          </Button>
        ) : null}
      </div>
      <p className="text-sm text-ink-muted">{t('changeOrders.help')}</p>
      {(query.data ?? []).length === 0 ? (
        <p className="text-ink-muted">{t('changeOrders.empty')}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {(query.data ?? []).map((c) => (
            <ChangeOrderCard key={`${c.id}-${c.lock}`} agreement={agreement} change={c} />
          ))}
        </ul>
      )}
      {creating ? (
        <Dialog open onOpenChange={(open) => !open && setCreating(false)} title={t('changeOrders.new')}>
          <form onSubmit={(e) => void create(e)} className="flex flex-col gap-4" noValidate>
            <TextField
              id="co-title"
              label={t('commercial.title')}
              required
              value={title}
              onChange={(e) => setTitle(e.target.value)}
            />
            <TextAreaField
              id="co-reason"
              label={t('changeOrders.reason')}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
            {failure ? (
              <p role="alert" className="text-danger">
                {failure}
              </p>
            ) : null}
            <div className="flex justify-end gap-2">
              <Button onClick={() => setCreating(false)}>{t('common.cancel')}</Button>
              <Button variant="primary" type="submit">
                {t('changeOrders.create')}
              </Button>
            </div>
          </form>
        </Dialog>
      ) : null}
    </section>
  );
}
