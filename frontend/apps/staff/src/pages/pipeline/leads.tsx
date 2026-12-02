/** Leads (FR-CRM-02): list with search and status, record with the conversion step (L-3), create and edit. */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  Dialog,
  EmptyState,
  ErrorState,
  Icon,
  LoadingState,
  NoPermissionState,
  SelectField,
  StatusBadge,
  TextField,
  type GridColumn,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useMemo, useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { serverErrors, type ServerErrors } from '../clients/shared';
import { ImportDialog } from '../clients/import';
import {
  ActivitiesPanel,
  CustomFieldInputs,
  CustomFieldValues,
  FieldErrors,
  LEAD_TONE,
  nameIn,
  toMajor,
  toMinor,
  type Lead,
} from './shared';

const STATUSES = ['new', 'contacted', 'qualified', 'disqualified', 'converted'] as const;
const recordRoute = getRouteApi('/app/leads/$leadId');

function LeadDialog({ lead, onClose }: { lead?: Lead; onClose: (created?: string) => void }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const sources = $api.useQuery('get', '/api/v1/crm/sources');
  const [values, setValues] = useState({
    name: lead?.name ?? '',
    company_name: lead?.company_name ?? '',
    contact_name: lead?.contact_name ?? '',
    email: lead?.email ?? '',
    phone: lead?.phone ?? '',
    currency: lead?.currency ?? 'EGP',
    value: lead ? toMajor(lead.value_minor, lead.currency) : '',
    source_id: lead?.source?.id ?? '',
  });
  const [custom, setCustom] = useState<Record<string, unknown>>(lead?.custom ?? {});
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const [busy, setBusy] = useState(false);
  const field = (name: keyof typeof values) => ({
    value: values[name],
    onChange: (e: { target: { value: string } }) => setValues((v) => ({ ...v, [name]: e.target.value })),
    error: errors.fields[name === 'value' ? 'value_minor' : name],
  });
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const minor = toMinor(values.value, values.currency);
    if (minor === null) {
      setErrors({ fields: { value_minor: t('crm.error.invalid_amount') } });
      return;
    }
    setBusy(true);
    const body = {
      name: values.name,
      company_name: values.company_name,
      contact_name: values.contact_name,
      email: values.email,
      phone: values.phone,
      currency: values.currency,
      value_minor: minor,
      source_id: values.source_id || null,
      custom,
    };
    try {
      if (lead) {
        await api.PATCH('/api/v1/leads/{lead_id}', {
          params: { path: { lead_id: lead.id }, header: { 'If-Match': `"${lead.version}"` } },
          body,
        });
        await queryClient.invalidateQueries();
        onClose();
      } else {
        const created = await api.POST('/api/v1/leads', { body });
        await queryClient.invalidateQueries();
        onClose(created.data?.id);
      }
    } catch (error) {
      setErrors(serverErrors(error, t, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t(lead ? 'lead.edit' : 'lead.new')}>
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        <FieldErrors errors={errors} />
        <TextField id="lead-name" label={t('lead.field.name')} required dir="auto" {...field('name')} />
        <TextField id="lead-company" label={t('lead.field.company')} dir="auto" {...field('company_name')} />
        <TextField id="lead-contact" label={t('lead.field.contact')} dir="auto" {...field('contact_name')} />
        <TextField id="lead-email" label={t('client.field.email')} type="email" dir="ltr" {...field('email')} />
        <TextField id="lead-phone" label={t('client.field.phone')} type="tel" dir="ltr" {...field('phone')} />
        <div className="flex gap-3">
          <TextField
            id="lead-value"
            className="flex-1"
            label={t('lead.field.value')}
            inputMode="decimal"
            dir="ltr"
            {...field('value')}
          />
          <TextField
            id="lead-currency"
            className="w-28"
            label={t('opportunity.field.currency')}
            dir="ltr"
            maxLength={3}
            {...field('currency')}
          />
        </div>
        <SelectField
          id="lead-source"
          label={t('lead.field.source')}
          options={[
            { value: '', label: '—' },
            ...(sources.data ?? [])
              .filter((s) => !s.archived)
              .map((s) => ({ value: s.id, label: nameIn({ en: s.name_en, ar: s.name_ar }, locale) })),
          ]}
          {...field('source_id')}
        />
        <CustomFieldInputs entity="leads" values={custom} onChange={setCustom} errors={errors.fields} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onClose()}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={busy}>
            {t('client.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function LeadsPage() {
  const { t, money } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const [q, setQ] = useState('');
  const [status, setStatus] = useState('');
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState(false);
  const leads = $api.useQuery('get', '/api/v1/leads', {
    params: { query: { q, 'filter[status]': status, limit: 100 } },
  });
  type Row = Schemas['LeadOut'];
  const columns = useMemo<GridColumn<Row>[]>(
    () => [
      {
        id: 'name',
        header: t('lead.field.name'),
        cell: (l) => (
          <Link to="/leads/$leadId" params={{ leadId: l.id }} className="font-medium text-brand-text hover:underline">
            <bdi>{l.name}</bdi>
          </Link>
        ),
      },
      { id: 'company', header: t('lead.field.company'), cell: (l) => <bdi>{l.company_name}</bdi> },
      {
        id: 'status',
        header: t('lead.field.status'),
        cell: (l) => (
          <StatusBadge tone={LEAD_TONE[l.status] ?? 'info'} label={t(`lead.status.${l.status}` as MessageKey)} />
        ),
      },
      {
        id: 'value',
        header: t('lead.field.value'),
        align: 'end',
        cell: (l) => <span className="ns-tabular">{money(l.value_minor, l.currency)}</span>,
      },
      { id: 'owner', header: t('client.field.owner'), cell: (l) => <bdi>{l.owner?.name}</bdi> },
    ],
    [t, money],
  );
  const error: unknown = leads.error;
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('lead.title')}</h1>
        <div className="flex flex-wrap gap-2">
          {can('crm.pipeline:manage') ? (
            <Button onClick={() => setImporting(true)}>
              <Icon name="upload" />
              {t('clients.import')}
            </Button>
          ) : null}
          {can('crm.export:manage') ? (
            <Button
              onClick={() =>
                window.location.assign(
                  `/api/v1/leads/export?${new URLSearchParams({ q, 'filter[status]': status }).toString()}`,
                )
              }
            >
              <Icon name="download" />
              {t('clients.export')}
            </Button>
          ) : null}
          {can('crm.pipeline:manage') ? (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Icon name="plus" />
              {t('lead.new')}
            </Button>
          ) : null}
        </div>
      </div>
      <search className="mb-4 flex flex-wrap items-start gap-3">
        <TextField
          id="leads-search"
          type="search"
          label={t('lead.search')}
          className="min-w-0 flex-[1_1_18rem]"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <SelectField
          id="leads-status"
          label={t('lead.field.status')}
          className="flex-[0_1_12rem]"
          value={status}
          options={[
            { value: '', label: t('lead.status.all') },
            ...STATUSES.map((s) => ({ value: s, label: t(`lead.status.${s}`) })),
          ]}
          onChange={(e) => setStatus(e.target.value)}
        />
      </search>
      <DataGrid
        label={t('lead.title')}
        columns={columns}
        rows={leads.data?.items}
        getRowId={(l) => l.id}
        status={
          leads.isPending
            ? 'loading'
            : error instanceof ProblemError && error.status === 403
              ? 'forbidden'
              : leads.isError
                ? 'error'
                : 'ready'
        }
        error={{ message: problemMessage(error, t('state.error.title')) }}
        onRetry={() => void leads.refetch()}
        forbiddenWho={t('clients.noPermission.who')}
        empty={
          q || status ? (
            <EmptyState
              variant="no-results"
              onClearFilters={() => {
                setQ('');
                setStatus('');
              }}
            />
          ) : (
            <EmptyState title={t('lead.empty.title')} body={t('lead.empty.body')} />
          )
        }
      />
      {creating ? (
        <LeadDialog
          onClose={(created) => {
            setCreating(false);
            if (created) void navigate({ to: '/leads/$leadId', params: { leadId: created } });
          }}
        />
      ) : null}
      <ImportDialog entity={importing ? 'leads' : null} onClose={() => setImporting(false)} />
    </>
  );
}

function ConvertDialog({ lead, onClose }: { lead: Lead; onClose: () => void }) {
  const { t } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const plan = $api.useQuery('get', '/api/v1/leads/{lead_id}/conversion', { params: { path: { lead_id: lead.id } } });
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const [busy, setBusy] = useState(false);
  const convert = async () => {
    setBusy(true);
    try {
      const done = await api.POST('/api/v1/leads/{lead_id}/convert', {
        params: { path: { lead_id: lead.id } },
        body: { confirmed: true },
      });
      await queryClient.invalidateQueries();
      onClose();
      if (done.data)
        void navigate({ to: '/opportunities/$opportunityId', params: { opportunityId: done.data.opportunity_id } });
    } catch (error) {
      setErrors(serverErrors(error, t, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  const planError: unknown = plan.error;
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('lead.convert.title')}>
      <div className="flex flex-col gap-4">
        <FieldErrors errors={errors} />
        {plan.isPending ? <LoadingState /> : null}
        {planError ? (
          <p role="alert" className="text-danger">
            {problemMessage(planError, t('state.error.title'))}
          </p>
        ) : null}
        {plan.data ? (
          <ul className="list-disc ps-5 text-ink-secondary">
            <li>
              {plan.data.creates_company
                ? t('lead.convert.newCompany', { name: plan.data.company_name })
                : t('lead.convert.reuseCompany', { name: plan.data.company_name })}
            </li>
            {plan.data.creates_contact ? <li>{t('lead.convert.newContact', { name: lead.contact_name })}</li> : null}
            {plan.data.contact_id ? <li>{t('lead.convert.reuseContact')}</li> : null}
            <li>{t('lead.convert.opportunity', { name: lead.name })}</li>
          </ul>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" busy={busy} disabled={!plan.data} onClick={() => void convert()}>
            {t('lead.convert.confirm')}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

export function LeadPage() {
  const { t, money } = useI18n();
  const { leadId } = recordRoute.useParams();
  const [editing, setEditing] = useState(false);
  const [converting, setConverting] = useState(false);
  const query = $api.useQuery('get', '/api/v1/leads/{lead_id}', { params: { path: { lead_id: leadId } } });
  const back = (
    <Link to="/leads" className="mb-4 inline-flex items-center gap-2 text-brand-text">
      <Icon name="back" />
      {t('lead.title')}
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
  const lead = query.data;
  const open = lead.status !== 'converted';
  return (
    <>
      {back}
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-heading-lg font-semibold">
            <bdi>{lead.name}</bdi>
          </h1>
          <StatusBadge tone={LEAD_TONE[lead.status] ?? 'info'} label={t(`lead.status.${lead.status}` as MessageKey)} />
        </div>
        <div className="flex flex-wrap gap-2">
          {lead.can_edit && open ? (
            <Button onClick={() => setEditing(true)}>
              <Icon name="edit" />
              {t('client.edit')}
            </Button>
          ) : null}
          {lead.can_edit && open && lead.status !== 'disqualified' ? (
            <Button variant="primary" onClick={() => setConverting(true)}>
              {t('lead.convert.action')}
            </Button>
          ) : null}
          {lead.converted_opportunity_id ? (
            <Link
              to="/opportunities/$opportunityId"
              params={{ opportunityId: lead.converted_opportunity_id }}
              className="inline-flex h-9 items-center rounded-md border border-input px-3 text-ink hover:bg-hover"
            >
              {t('lead.convert.open')}
            </Link>
          ) : null}
        </div>
      </header>
      <div className="flex flex-col gap-6">
        <section aria-labelledby="lead-details" className="rounded-lg border border-line bg-surface p-5">
          <h2 id="lead-details" className="mb-4 text-heading-sm font-semibold">
            {t('client.details')}
          </h2>
          <dl className="grid gap-4 sm:grid-cols-2">
            {(
              [
                ['lead.field.company', lead.company_name],
                ['lead.field.contact', lead.contact_name],
                ['client.field.email', lead.email],
                ['client.field.phone', lead.phone],
                ['lead.field.value', money(lead.value_minor, lead.currency)],
                ['client.field.owner', lead.owner?.name ?? ''],
              ] as [MessageKey, string][]
            ).map(([label, value]) => (
              <div key={label} className="flex flex-col gap-1">
                <dt className="text-sm text-ink-muted">{t(label)}</dt>
                <dd>{value ? <bdi>{value}</bdi> : <span className="text-ink-muted">{t('client.notSet')}</span>}</dd>
              </div>
            ))}
            <CustomFieldValues entity="leads" values={lead.custom} />
          </dl>
        </section>
        <ActivitiesPanel links={{ lead_id: lead.id }} canAdd={lead.can_edit && open} />
      </div>
      {editing ? <LeadDialog lead={lead} onClose={() => setEditing(false)} /> : null}
      {converting ? <ConvertDialog lead={lead} onClose={() => setConverting(false)} /> : null}
    </>
  );
}
