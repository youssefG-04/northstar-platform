/** E-invoicing (S1.8, N-8): what the tax authority needs to know, and where an invoice stands with it. */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, Dialog, Icon, SelectField, StatusBadge, TextField, type Tone } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import type { Invoice } from './shared';

type Submission = Schemas['EInvoiceOut'];
const ADDRESS = ['governorate', 'city', 'street', 'building'] as const;
const TONES: Record<Submission['status'], Tone> = {
  waiting: 'warning',
  sent: 'info',
  accepted: 'success',
  rejected: 'danger',
};

export function RegistrationStatus({ status }: { status: Submission['status'] }) {
  const { t } = useI18n();
  return <StatusBadge tone={TONES[status]} label={t(`einvoice.status.${status}`)} />;
}

/** A dialog that saves one form and shows the server's messages. */
function FormDialog({
  title,
  help,
  save,
  onClose,
  children,
}: {
  title: string;
  help?: string;
  save: () => Promise<unknown>;
  onClose: () => void;
  children: (errors: Record<string, string>) => ReactNode;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await save();
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      const found = fieldErrors(error, t);
      setErrors(found);
      setFailure(found.legal_entity_id ?? problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={title} {...(help ? { description: help } : {})}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        {children(errors)}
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
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

type Address = Record<(typeof ADDRESS)[number], string>;

function AddressFields<T extends Address>({
  form,
  errors,
  onChange,
}: {
  form: T;
  errors: Record<string, string>;
  onChange: (form: T) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {ADDRESS.map((name) => (
        <TextField
          key={name}
          id={`einvoice-${name}`}
          label={t(`einvoice.${name}`)}
          required
          value={form[name]}
          error={errors[name]}
          onChange={(e) => onChange({ ...form, [name]: e.target.value })}
        />
      ))}
    </div>
  );
}

export function EInvoicingDialog({
  entity,
  profile,
  onClose,
}: {
  entity: Schemas['EntityOut'];
  profile: Schemas['EInvoiceProfileOut'] | undefined;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    enabled: profile?.enabled ?? true,
    activity_code: profile?.activity_code ?? '',
    item_code: profile?.item_code ?? '',
    branch: profile?.branch ?? '0',
    governorate: profile?.governorate ?? '',
    city: profile?.city ?? '',
    street: profile?.street ?? '',
    building: profile?.building ?? '',
  });
  return (
    <FormDialog
      title={t('einvoice.settings', { name: entity.name_en || entity.name_ar })}
      help={t('einvoice.settingsHelp')}
      onClose={onClose}
      save={() =>
        api.PUT('/api/v1/finance/e-invoicing/{legal_entity_id}', {
          params: { path: { legal_entity_id: entity.id } },
          body: form,
        })
      }
    >
      {(errors) => (
        <>
          <label className="flex items-start gap-2">
            <input
              type="checkbox"
              className="mt-1"
              checked={form.enabled}
              onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
            />
            <span>{t('einvoice.enabled')}</span>
          </label>
          <div className="grid gap-3 sm:grid-cols-3">
            {(['activity_code', 'item_code', 'branch'] as const).map((name) => (
              <TextField
                key={name}
                id={`einvoice-${name}`}
                label={t(`einvoice.${name}`)}
                required
                value={form[name]}
                error={errors[name]}
                onChange={(e) => setForm({ ...form, [name]: e.target.value })}
              />
            ))}
          </div>
          <AddressFields form={form} errors={errors} onChange={setForm} />
        </>
      )}
    </FormDialog>
  );
}

function ClientDialog({
  invoice,
  details,
  onClose,
}: {
  invoice: Invoice;
  details: Schemas['ClientTaxDetails'] | null | undefined;
  onClose: () => void;
}) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    kind: details?.kind ?? ('B' as const),
    country: details?.country ?? 'EG',
    governorate: details?.governorate ?? '',
    city: details?.city ?? '',
    street: details?.street ?? '',
    building: details?.building ?? '',
  });
  return (
    <FormDialog
      title={t('einvoice.client')}
      help={t('einvoice.clientHelp')}
      onClose={onClose}
      save={() =>
        api.PUT('/api/v1/invoices/{invoice_id}/client-tax-details', {
          params: { path: { invoice_id: invoice.id } },
          body: form,
        })
      }
    >
      {(errors) => (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <SelectField
              id="einvoice-kind"
              label={t('einvoice.kind')}
              value={form.kind}
              options={(['B', 'P', 'F'] as const).map((k) => ({ value: k, label: t(`einvoice.kind.${k}`) }))}
              onChange={(e) => {
                const kind = (['B', 'P', 'F'] as const).find((k) => k === e.target.value) ?? 'B';
                setForm({ ...form, kind, country: kind === 'F' ? '' : 'EG' });
              }}
            />
            {form.kind === 'F' ? (
              <TextField
                id="einvoice-country"
                label={t('einvoice.country')}
                hint={t('einvoice.countryHint')}
                required
                maxLength={2}
                value={form.country}
                error={errors.country}
                onChange={(e) => setForm({ ...form, country: e.target.value })}
              />
            ) : null}
          </div>
          <AddressFields form={form} errors={errors} onChange={setForm} />
        </>
      )}
    </FormDialog>
  );
}

function AnswerDialog({ submission, onClose }: { submission: Submission; onClose: () => void }) {
  const { t } = useI18n();
  const [accepted, setAccepted] = useState(true);
  const [text, setText] = useState('');
  return (
    <FormDialog
      title={t('einvoice.answer', { number: submission.number })}
      onClose={onClose}
      save={() =>
        api.POST('/api/v1/e-invoices/{einvoice_id}/answer', {
          params: { path: { einvoice_id: submission.id } },
          body: accepted ? { authority_id: text } : { errors: text },
        })
      }
    >
      {(errors) => (
        <>
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-2 font-medium">{t('einvoice.answered')}</legend>
            {([true, false] as const).map((value) => (
              <label key={String(value)} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="einvoice-answer"
                  checked={accepted === value}
                  onChange={() => {
                    setAccepted(value);
                    setText('');
                  }}
                />
                {t(value ? 'einvoice.status.accepted' : 'einvoice.status.rejected')}
              </label>
            ))}
          </fieldset>
          <TextField
            id="einvoice-text"
            label={t(accepted ? 'einvoice.authorityId' : 'einvoice.why')}
            required
            value={text}
            error={errors.authority_id}
            onChange={(e) => setText(e.target.value)}
          />
        </>
      )}
    </FormDialog>
  );
}

export function Registration({ invoice }: { invoice: Invoice }) {
  const { t, date } = useI18n();
  const { can } = useAuth();
  const queryClient = useQueryClient();
  const blocked = invoice.issues.includes('no_client_details');
  const [dialog, setDialog] = useState<'client' | Submission | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const query = $api.useQuery(
    'get',
    '/api/v1/invoices/{invoice_id}/e-invoices',
    { params: { path: { invoice_id: invoice.id } } },
    { enabled: blocked || invoice.einvoice !== '' },
  );
  if (!query.data) return null;
  const { client, client_tax_id, submissions } = query.data;
  const retry = async (s: Submission) => {
    setFailure(null);
    try {
      await api.POST('/api/v1/e-invoices/{einvoice_id}/retry', { params: { path: { einvoice_id: s.id } } });
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <section aria-labelledby="einvoice-heading" className="mb-6 flex flex-col gap-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="einvoice-heading" className="text-heading-sm font-semibold">
          {t('einvoice.title')}
        </h2>
        {can('finance.invoices:draft') ? (
          <Button compact onClick={() => setDialog('client')}>
            {t('einvoice.client')}
          </Button>
        ) : null}
      </div>
      {blocked && !client_tax_id ? (
        <p>
          <Link to="/clients/$companyId" params={{ companyId: invoice.company_id }} className="text-brand-text">
            {t('einvoice.addTaxId')}
          </Link>
        </p>
      ) : null}
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {submissions.length ? (
        <ul className="flex flex-col divide-y divide-line border-y border-line">
          {submissions.map((s) => (
            <li key={s.id} className="flex flex-wrap items-start justify-between gap-3 py-3">
              <span className="flex min-w-0 flex-col gap-1">
                <span>
                  <bdi className="ns-code">{s.number}</bdi> · {date(s.decided_at ?? s.created_at)}
                </span>
                {s.authority_id ? <bdi className="ns-code text-sm break-all">{s.authority_id}</bdi> : null}
                {s.errors.map((e) => (
                  <bdi key={e} className="text-sm text-danger">
                    {e}
                  </bdi>
                ))}
              </span>
              <span className="flex flex-wrap items-center gap-2">
                <RegistrationStatus status={s.status} />
                {s.can_record ? (
                  <>
                    <Button asChild compact>
                      <a href={`/api/v1/e-invoices/${s.id}/document`} download>
                        <Icon name="download" />
                        {t('einvoice.document')}
                      </a>
                    </Button>
                    <Button compact variant="primary" onClick={() => setDialog(s)}>
                      {t('einvoice.record')}
                    </Button>
                  </>
                ) : null}
                {s.can_retry ? (
                  <Button compact variant="primary" onClick={() => void retry(s)}>
                    {t('einvoice.retry')}
                  </Button>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      ) : null}
      {dialog === 'client' ? (
        <ClientDialog invoice={invoice} details={client} onClose={() => setDialog(null)} />
      ) : dialog ? (
        <AnswerDialog submission={dialog} onClose={() => setDialog(null)} />
      ) : null}
    </section>
  );
}
