/** An invoice (S-52). A draft's lines can be reworded, taxed and completed with lines added by hand; work that was
 * billed keeps its quantity and price. Once issued nothing changes (L-13). */
import { $api, api } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, ErrorState, Icon, LoadingState, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link } from '@tanstack/react-router';
import { useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors, lockHeader, percent, UNITS, useCatalogue, type Unit } from '../commercial/shared';
import { SendDialog } from '../commercial/proposals';
import { toMajor, toMinor } from '../pipeline/shared';
import { today } from '../time/task';
import { CreditDialog } from './credit';
import { RecordPayment } from './payments';
import { Registration } from './registration';
import { InvoiceStatus, Issues, PdfLink, useClientName, type Invoice } from './shared';

const route = getRouteApi('/app/invoices/$invoiceId');
type Line = Invoice['lines'][number];

interface Draft {
  key: string;
  line: Line | null; // null: a new line added by hand
  description_en: string;
  description_ar: string;
  tax_code_id: string;
  quantity: string;
  unit: Unit;
  price: string;
  reason: string;
}

let counter = 0;
const toDraft = (line: Line, currency: string): Draft => ({
  key: line.id,
  line,
  description_en: line.description_en,
  description_ar: line.description_ar,
  tax_code_id: line.tax_code_id ?? '',
  quantity: line.quantity,
  unit: (UNITS as readonly string[]).includes(line.unit) ? (line.unit as Unit) : 'item',
  price: toMajor(line.unit_price_minor, currency),
  reason: line.reason,
});

function LinesForm({ invoice, onDone }: { invoice: Invoice; onDone: () => void }) {
  const { t, money, locale } = useI18n();
  const queryClient = useQueryClient();
  const { taxCodes } = useCatalogue(invoice.legal_entity_id);
  const [lines, setLines] = useState(() => invoice.lines.map((l) => toDraft(l, invoice.currency)));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const change = (key: string, values: Partial<Draft>) =>
    setLines(lines.map((l) => (l.key === key ? { ...l, ...values } : l)));
  // Parts of one billed item (one per tax code) go together: the server refuses half of it.
  const add = () =>
    setLines([
      ...lines,
      {
        key: `new-${++counter}`,
        line: null,
        description_en: '',
        description_ar: '',
        tax_code_id: lines[0]?.tax_code_id ?? '',
        quantity: '1',
        unit: 'item',
        price: '',
        reason: '',
      },
    ]);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await api.PATCH('/api/v1/invoices/{invoice_id}', {
        params: { path: { invoice_id: invoice.id }, header: lockHeader(invoice.version) },
        body: {
          lines: lines.map((l) => ({
            ...(l.line ? { id: l.line.id } : {}),
            description_en: l.description_en,
            description_ar: l.description_ar,
            ...(l.tax_code_id ? { tax_code_id: l.tax_code_id } : {}),
            quantity: l.quantity.replace('٫', '.') || '0',
            unit: l.unit,
            unit_price_minor: toMinor(l.price, invoice.currency) ?? 0,
            reason: l.reason,
          })),
        },
      });
      await queryClient.invalidateQueries();
      onDone();
    } catch (error) {
      const found = fieldErrors(error, t);
      setErrors(found);
      setFailure(found.lines ?? problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
      {lines.map((l, i) => {
        const id = `line-${i}`;
        const manual = l.line === null || l.line.kind === 'manual';
        const error = (name: string) => errors[`lines[${i}].${name}`];
        return (
          <fieldset key={l.key} className="flex flex-col gap-3 rounded-md border border-line p-4">
            <legend className="px-1 text-sm font-medium">{t('billing.line', { n: i + 1 })}</legend>
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                id={`${id}-en`}
                label={t('billing.descriptionEn')}
                value={l.description_en}
                error={error('description_en')}
                onChange={(e) => change(l.key, { description_en: e.target.value })}
              />
              <TextField
                id={`${id}-ar`}
                label={t('billing.descriptionAr')}
                dir="rtl"
                value={l.description_ar}
                onChange={(e) => change(l.key, { description_ar: e.target.value })}
              />
              <SelectField
                id={`${id}-tax`}
                label={t('commercial.lines.tax')}
                value={l.tax_code_id}
                error={error('tax_code_id')}
                options={[
                  { value: '', label: t('billing.chooseTax') },
                  ...taxCodes.map((c) => ({
                    value: c.id,
                    label: `${c.code} ${locale === 'ar' ? c.name_ar || c.name_en : c.name_en || c.name_ar}`.trim(),
                  })),
                ]}
                onChange={(e) => change(l.key, { tax_code_id: e.target.value })}
              />
              {manual ? (
                <>
                  <TextField
                    id={`${id}-reason`}
                    label={t('billing.reason')}
                    hint={t('billing.reasonHint')}
                    required
                    value={l.reason}
                    error={error('reason')}
                    onChange={(e) => change(l.key, { reason: e.target.value })}
                  />
                  <TextField
                    id={`${id}-quantity`}
                    label={t('commercial.lines.quantity')}
                    inputMode="decimal"
                    value={l.quantity}
                    error={error('quantity')}
                    onChange={(e) => change(l.key, { quantity: e.target.value })}
                  />
                  <TextField
                    id={`${id}-price`}
                    label={t('billing.price', { currency: invoice.currency })}
                    inputMode="decimal"
                    value={l.price}
                    error={error('unit_price_minor')}
                    onChange={(e) => change(l.key, { price: e.target.value })}
                  />
                </>
              ) : (
                <p className="self-end pb-2 text-sm text-ink-muted">
                  {t('billing.sourced', { amount: money(l.line?.total_minor ?? 0, invoice.currency) })}
                </p>
              )}
            </div>
            <Button
              type="button"
              compact
              className="self-start"
              aria-label={t('billing.removeLine', { n: i + 1 })}
              onClick={() => setLines(lines.filter((x) => x.key !== l.key))}
            >
              <Icon name="close" size={16} />
              {t('billing.remove')}
            </Button>
          </fieldset>
        );
      })}
      <Button type="button" className="self-start" onClick={add}>
        <Icon name="plus" />
        {t('billing.addLine')}
      </Button>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <div className="flex justify-end gap-2">
        <Button type="button" onClick={onDone}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" variant="primary">
          {t('common.save')}
        </Button>
      </div>
    </form>
  );
}

function LinesTable({ invoice }: { invoice: Invoice }) {
  const f = useI18n();
  const { t, locale, money, number } = f;
  const text = (l: Line) =>
    locale === 'ar' ? l.description_ar || l.description_en : l.description_en || l.description_ar;
  return (
    <ul className="flex flex-col divide-y divide-line border-y border-line">
      {invoice.lines.map((l) => (
        <li key={l.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
          <span className="flex min-w-0 flex-col gap-1">
            <bdi>{text(l)}</bdi>
            <span className="text-sm text-ink-muted">
              {t(`billing.kind.${l.kind}` as MessageKey)}
              {l.project_id ? (
                <>
                  {' · '}
                  <Link to="/projects/$projectId" params={{ projectId: l.project_id }} className="text-brand-text">
                    <bdi>{l.project_name}</bdi>
                  </Link>
                </>
              ) : null}
              {l.reason ? (
                <>
                  {' · '}
                  <bdi>{l.reason}</bdi>
                </>
              ) : null}
            </span>
          </span>
          <span className="flex flex-col gap-1 sm:items-end">
            <span className="ns-tabular font-medium">{money(l.total_minor, invoice.currency)}</span>
            <span className="ns-tabular text-sm text-ink-muted">
              {l.tax_included
                ? null
                : `${number(Number(l.quantity), { maximumFractionDigits: 5 })} × ${money(l.unit_price_minor, invoice.currency)} · `}
              {l.tax_code_id ? t('billing.taxAt', { rate: percent(l.tax_bp, f) }) : t('billing.issue.missing_tax_code')}
            </span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-sm text-ink-muted">{label}</dt>
      <dd>{children}</dd>
    </div>
  );
}

/** What was paid and credited, and what is still owed. */
function Settled({ invoice }: { invoice: Invoice }) {
  const { t, money, date } = useI18n();
  return (
    <section aria-labelledby="settled-heading" className="mt-8">
      <h2 id="settled-heading" className="mb-2 text-heading-sm font-semibold">
        {t('billing.settled')}
      </h2>
      <ul className="flex flex-col divide-y divide-line border-y border-line">
        {invoice.payments.map((p) => (
          <li key={p.payment_id} className="flex flex-wrap justify-between gap-2 py-2">
            <span>
              {t('billing.pay.title', { reference: p.reference })} · {date(p.received_on)}
            </span>
            <span className="ns-tabular">{money(p.amount_minor, invoice.currency)}</span>
          </li>
        ))}
        {invoice.credit_notes.map((c) => (
          <li key={c.id} className="flex flex-wrap justify-between gap-2 py-2">
            <span>
              {t('billing.credit.one')} <bdi className="ns-code">{c.number}</bdi> · {date(c.issue_date)} ·{' '}
              <bdi>{c.reason}</bdi>{' '}
              {(['en', 'ar'] as const).map((lang) => (
                <a
                  key={lang}
                  href={`/api/v1/credit-notes/${c.id}/pdf?lang=${lang}`}
                  target="_blank"
                  rel="noopener"
                  className="ms-2 text-brand-text underline"
                  aria-label={`${t(lang === 'ar' ? 'billing.pdfArabic' : 'billing.pdfEnglish')} ${c.number}`}
                >
                  {t(lang === 'ar' ? 'billing.pdfArabic' : 'billing.pdfEnglish')}
                </a>
              ))}
            </span>
            <span className="ns-tabular">{money(c.total_minor, invoice.currency)}</span>
          </li>
        ))}
        <li className="flex justify-between gap-2 py-2 font-semibold">
          <span>{t('billing.owed')}</span>
          <span className="ns-tabular">{money(invoice.owed_minor, invoice.currency)}</span>
        </li>
      </ul>
    </section>
  );
}

function Record({ invoice }: { invoice: Invoice }) {
  const f = useI18n();
  const { t, money, date, number, locale } = f;
  const clientName = useClientName();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [dialog, setDialog] = useState<'issue' | 'discard' | 'send' | 'remind' | 'credit' | 'pay' | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const params = { path: { invoice_id: invoice.id }, header: lockHeader(invoice.version) };
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(Object.values(fieldErrors(error, t))[0] ?? problemMessage(error, t('state.error.title')));
    }
    setDialog(null);
  };
  const issue = () =>
    run(() =>
      api.POST('/api/v1/invoices/{invoice_id}/issue', {
        params: {
          path: params.path,
          header: { ...params.header, 'Idempotency-Key': `issue-${invoice.id}-${invoice.version}` },
        },
        body: { today: today() },
      }),
    );
  const issuable = invoice.can_issue && invoice.issues.length === 0 && !invoice.needs_second_person;
  const sendable = invoice.einvoice === '' || invoice.einvoice === 'accepted'; // N-8
  return (
    <>
      <Link to="/invoices" className="mb-2 inline-flex items-center gap-1 text-brand-text">
        <Icon name="back" size={16} />
        {t('billing.title')}
      </Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col gap-2">
          <h1 className="text-heading-lg font-semibold">
            {invoice.number ? (
              <bdi className="ns-code">{invoice.number}</bdi>
            ) : (
              t('billing.draftOf', { name: invoice.agreement_number })
            )}
          </h1>
          <p className="flex flex-wrap items-center gap-2">
            <Link to="/clients/$companyId" params={{ companyId: invoice.company_id }} className="text-brand-text">
              <bdi>{clientName(invoice)}</bdi>
            </Link>
            <InvoiceStatus invoice={invoice} />
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <PdfLink id={invoice.id} lang="en" />
          <PdfLink id={invoice.id} lang="ar" />
          {invoice.status === 'issued' && sendable ? (
            <Button onClick={() => setDialog('send')}>{t('billing.send')}</Button>
          ) : null}
          {invoice.status === 'issued' && sendable && invoice.owed_minor > 0 ? (
            <Button onClick={() => setDialog('remind')}>{t('billing.remind')}</Button>
          ) : null}
          {invoice.can_credit ? <Button onClick={() => setDialog('credit')}>{t('billing.credit.new')}</Button> : null}
          {invoice.can_pay ? (
            <Button variant="primary" onClick={() => setDialog('pay')}>
              {t('billing.pay.record')}
            </Button>
          ) : null}
          {invoice.can_edit ? <Button onClick={() => setDialog('discard')}>{t('billing.discard')}</Button> : null}
          {invoice.can_request_approval ? (
            <Button
              variant="primary"
              onClick={() => void run(() => api.POST('/api/v1/invoices/{invoice_id}/request-approval', { params }))}
            >
              {t('billing.requestApproval')}
            </Button>
          ) : null}
          {issuable ? (
            <Button variant="primary" onClick={() => setDialog('issue')}>
              <Icon name="check" />
              {t('billing.issue')}
            </Button>
          ) : null}
        </div>
      </div>
      {invoice.status === 'issued' ? (
        <p className="mb-6 flex items-center gap-2 rounded-md border border-line bg-subtle p-3">
          <Icon name="lock" />
          {t('billing.locked')}
        </p>
      ) : null}
      {invoice.approval_id ? (
        <p role="status" className="mb-6 rounded-md border border-line bg-subtle p-3">
          {t('billing.waiting')}
        </p>
      ) : invoice.status === 'draft' ? (
        <div className="mb-6">
          <Issues invoice={invoice} />
        </div>
      ) : null}
      {failure ? (
        <p role="alert" className="mb-4 text-danger">
          {failure}
        </p>
      ) : null}
      <Registration invoice={invoice} />
      <dl className="mb-6 grid gap-4 sm:grid-cols-4">
        <Fact label={t('billing.agreement')}>
          <Link
            to="/agreements/$agreementId"
            params={{ agreementId: invoice.agreement_id }}
            className="text-brand-text"
          >
            <bdi className="ns-code">{invoice.agreement_number}</bdi>
          </Link>
        </Fact>
        <Fact label={t('billing.entity')}>
          <bdi>
            {locale === 'ar'
              ? invoice.entity_name_ar || invoice.entity_name_en
              : invoice.entity_name_en || invoice.entity_name_ar}
          </bdi>
        </Fact>
        <Fact label={t('billing.issued')}>{invoice.issue_date ? date(invoice.issue_date) : '—'}</Fact>
        <Fact label={t('billing.due')}>
          {invoice.due_date ? date(invoice.due_date) : t('billing.terms', { days: number(invoice.payment_terms_days) })}
        </Fact>
        {invoice.approved_by_name ? (
          <Fact label={t('billing.approvedBy')}>
            <bdi>{invoice.approved_by_name}</bdi>
          </Fact>
        ) : null}
        {invoice.sent_to ? (
          <Fact label={t('billing.sentTo')}>
            <bdi>{invoice.sent_to}</bdi>
          </Fact>
        ) : null}
        {invoice.base_currency !== invoice.currency && invoice.fx_rate && invoice.fx_date ? (
          <Fact label={t('billing.inBase', { currency: invoice.base_currency })}>
            <span className="ns-tabular">{money(invoice.base_total_minor ?? 0, invoice.base_currency)}</span>
            <span className="block text-sm text-ink-muted">
              {t('billing.rate', {
                rate: number(Number(invoice.fx_rate), { maximumFractionDigits: 8 }),
                source: invoice.fx_source,
                date: date(invoice.fx_date),
              })}
            </span>
          </Fact>
        ) : null}
      </dl>
      <section aria-labelledby="lines-heading">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h2 id="lines-heading" className="text-heading-sm font-semibold">
            {t('commercial.lines')}
          </h2>
          {invoice.can_edit && !editing ? (
            <Button onClick={() => setEditing(true)}>
              <Icon name="edit" />
              {t('billing.editLines')}
            </Button>
          ) : null}
        </div>
        {editing && invoice.can_edit ? (
          <LinesForm invoice={invoice} onDone={() => setEditing(false)} />
        ) : (
          <>
            <LinesTable invoice={invoice} />
            <dl className="ms-auto mt-4 flex flex-col gap-1 sm:max-w-80">
              {(
                [
                  ['billing.net', invoice.net_minor],
                  ['billing.tax', invoice.tax_minor],
                  ['commercial.total', invoice.total_minor],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="flex justify-between gap-4 last:font-semibold">
                  <dt>{t(label)}</dt>
                  <dd className="ns-tabular">{money(value, invoice.currency)}</dd>
                </div>
              ))}
            </dl>
          </>
        )}
      </section>
      {invoice.status === 'issued' ? <Settled invoice={invoice} /> : null}
      {dialog === 'issue' || dialog === 'discard' ? (
        <Dialog
          open
          onOpenChange={(open) => !open && setDialog(null)}
          title={t(dialog === 'issue' ? 'billing.issue' : 'billing.discard')}
          description={t(dialog === 'issue' ? 'billing.issueHelp' : 'billing.discardHelp')}
        >
          <div className="flex justify-end gap-2">
            <Button onClick={() => setDialog(null)}>{t('common.cancel')}</Button>
            <Button
              variant="primary"
              onClick={() =>
                void (dialog === 'issue'
                  ? issue()
                  : run(() => api.POST('/api/v1/invoices/{invoice_id}/void-draft', { params })))
              }
            >
              {t(dialog === 'issue' ? 'billing.issueNow' : 'billing.discard')}
            </Button>
          </div>
        </Dialog>
      ) : null}
      {dialog === 'credit' ? <CreditDialog invoice={invoice} onClose={() => setDialog(null)} /> : null}
      {dialog === 'pay' ? <RecordPayment invoice={invoice} onClose={() => setDialog(null)} /> : null}
      {dialog === 'send' || dialog === 'remind' ? (
        <SendDialog
          title={t(dialog === 'send' ? 'billing.send' : 'billing.remind')}
          help={t(dialog === 'send' ? 'billing.sendHelp' : 'billing.remindHelp')}
          withLanguage
          onClose={() => setDialog(null)}
          onSend={async (email, language) => {
            await api.POST('/api/v1/invoices/{invoice_id}/send', {
              params,
              body: { email, language, reminder: dialog === 'remind' },
            });
            await queryClient.invalidateQueries();
          }}
        />
      ) : null}
    </>
  );
}

export function InvoicePage() {
  const { t } = useI18n();
  const { invoiceId } = route.useParams();
  const query = $api.useQuery('get', '/api/v1/invoices/{invoice_id}', { params: { path: { invoice_id: invoiceId } } });
  if (query.isPending) return <LoadingState />;
  if (query.isError)
    return (
      <ErrorState message={problemMessage(query.error, t('state.error.title'))} onRetry={() => void query.refetch()} />
    );
  return <Record invoice={query.data} />;
}
