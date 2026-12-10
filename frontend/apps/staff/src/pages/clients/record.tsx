/**
 * S-21 Client record, S0.8 form: header, details and contacts. The Work, Money, Results, Activity and Files tabs of
 * Client 360 arrive with their modules (R1/R2).
 */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  EmptyState,
  ErrorState,
  Icon,
  LoadingState,
  Menu,
  NoPermissionState,
  SelectField,
  StatusBadge,
  Dialog,
  type GridColumn,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useMemo, useState, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { OpportunityDialog } from '../pipeline/board';
import { ActivitiesPanel, CustomFieldValues, nameIn, OpportunityLink, OUTCOME_TONE } from '../pipeline/shared';
import { CompanyDialog, ContactDialog } from './forms';
import { PortalUsers } from './portal';
import { displayName, LifecycleBadge, type Company, type Contact } from './shared';

const route = getRouteApi('/app/clients/$companyId');

function Detail({ label, children, wide }: { label: string; children: ReactNode; wide?: boolean }) {
  const { t } = useI18n();
  return (
    <div className={wide ? 'flex flex-col gap-1 sm:col-span-2' : 'flex flex-col gap-1'}>
      <dt className="text-sm text-ink-muted">{label}</dt>
      <dd className="min-w-0 break-words text-ink">
        {children || <span className="text-ink-muted">{t('client.notSet')}</span>}
      </dd>
    </div>
  );
}

function Details({ company }: { company: Company }) {
  const { t } = useI18n();
  return (
    <section aria-labelledby="client-details" className="rounded-lg border border-line bg-surface p-5">
      <h2 id="client-details" className="mb-4 text-heading-sm font-semibold">
        {t('client.details')}
      </h2>
      <dl className="grid gap-4 sm:grid-cols-2">
        <Detail label={t('client.field.nameEn')}>
          {company.name.en ? <bdi lang="en">{company.name.en}</bdi> : null}
        </Detail>
        <Detail label={t('client.field.nameAr')}>
          {company.name.ar ? <bdi lang="ar">{company.name.ar}</bdi> : null}
        </Detail>
        <Detail label={t('client.field.industry')}>{company.industry ? <bdi>{company.industry}</bdi> : null}</Detail>
        <Detail label={t('client.field.website')}>
          {company.website ? (
            <a
              href={company.website}
              target="_blank"
              rel="noopener noreferrer"
              className="text-brand-text underline"
              dir="ltr"
            >
              {company.domain}
            </a>
          ) : null}
        </Detail>
        <Detail label={t('client.field.email')}>
          {company.email ? (
            <a href={`mailto:${company.email}`} className="text-brand-text underline" dir="ltr">
              {company.email}
            </a>
          ) : null}
        </Detail>
        <Detail label={t('client.field.phone')}>
          {company.phone ? (
            <a href={`tel:${company.phone}`} className="text-brand-text underline" dir="ltr">
              {company.phone}
            </a>
          ) : null}
        </Detail>
        <Detail label={t('client.field.taxId')}>
          {company.tax_id ? <bdi className="ns-tabular">{company.tax_id}</bdi> : null}
        </Detail>
        <Detail label={t('client.field.owner')}>{company.owner ? <bdi>{company.owner.name}</bdi> : null}</Detail>
        <Detail label={t('client.field.accountManager')}>
          {company.account_manager ? <bdi>{company.account_manager.name}</bdi> : null}
        </Detail>
        <CustomFieldValues entity="companies" values={company.custom} />
        <Detail wide label={t('client.field.notes')}>
          {company.notes ? (
            <p className="whitespace-pre-line" dir="auto">
              {company.notes}
            </p>
          ) : null}
        </Detail>
      </dl>
    </section>
  );
}

function Contacts({ company }: { company: Company }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState<Contact | 'new' | null>(null);
  const contacts = $api.useQuery('get', '/api/v1/contacts', {
    params: { query: { 'filter[company_id]': company.id, limit: 200 } },
  });
  const columns = useMemo<GridColumn<Contact>[]>(
    () => [
      { id: 'name', header: t('contact.field.name'), cell: (c) => <bdi className="font-medium">{c.name}</bdi> },
      { id: 'job', header: t('contact.field.jobTitle'), cell: (c) => <bdi>{c.job_title}</bdi> },
      { id: 'email', header: t('client.field.email'), cell: (c) => <span dir="ltr">{c.email}</span> },
      { id: 'phone', header: t('client.field.phone'), cell: (c) => <span dir="ltr">{c.phone}</span> },
      {
        id: 'channel',
        header: t('contact.field.channel'),
        cell: (c) => (c.preferred_channel ? t(`contact.channel.${c.preferred_channel}`) : ''),
      },
      {
        id: 'actions',
        header: '',
        align: 'end',
        cell: (c) =>
          c.can_edit ? (
            <Button
              variant="ghost"
              compact
              aria-label={t('contact.edit', { name: c.name })}
              onClick={() => setEditing(c)}
            >
              <Icon name="edit" />
            </Button>
          ) : null,
      },
    ],
    [t],
  );
  const error: unknown = contacts.error;
  return (
    <section aria-labelledby="client-contacts" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="client-contacts" className="text-heading-sm font-semibold">
          {t('client.contacts')}
        </h2>
        {company.can_edit ? (
          <Button onClick={() => setEditing('new')}>
            <Icon name="plus" />
            {t('client.contacts.add')}
          </Button>
        ) : null}
      </div>
      <DataGrid
        label={t('client.contacts')}
        columns={columns}
        rows={contacts.data?.items}
        getRowId={(c) => c.id}
        status={contacts.isPending ? 'loading' : contacts.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(error, t('state.error.title')) }}
        onRetry={() => void contacts.refetch()}
        empty={<EmptyState title={t('client.contacts.empty.title')} body={t('client.contacts.empty.body')} />}
      />
      {editing ? (
        <ContactDialog
          open
          onOpenChange={(open) => !open && setEditing(null)}
          companyId={company.id}
          {...(editing === 'new' ? {} : { contact: editing })}
        />
      ) : null}
    </section>
  );
}

export function ClientPage() {
  const { t, locale } = useI18n();
  const { companyId } = route.useParams();
  const [editing, setEditing] = useState(false);
  const [merging, setMerging] = useState(false);
  const { can, has } = useAuth();
  const queryClient = useQueryClient();
  const toggleArchive = async () => {
    if (!company.data) return;
    const path = company.data.archived
      ? '/api/v1/companies/{company_id}/restore'
      : '/api/v1/companies/{company_id}/archive';
    await api.POST(path, {
      params: { path: { company_id: company.data.id }, header: { 'If-Match': `"${company.data.version}"` } },
    });
    await queryClient.invalidateQueries();
  };
  const company = $api.useQuery('get', '/api/v1/companies/{company_id}', {
    params: { path: { company_id: companyId } },
  });
  const error: unknown = company.error;
  const back = (
    <Link to="/clients" className="mb-4 inline-flex items-center gap-2 text-brand-text">
      <Icon name="back" />
      {t('client.back')}
    </Link>
  );
  if (company.isPending)
    return (
      <>
        {back}
        <LoadingState label={t('clients.title')} />
      </>
    );
  if (error instanceof ProblemError && (error.status === 403 || error.status === 404)) {
    return (
      <>
        {back}
        <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />
      </>
    );
  }
  if (company.isError || !company.data) {
    return (
      <>
        {back}
        <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void company.refetch()} />
      </>
    );
  }
  const data = company.data;
  const name = displayName(data.name, locale);
  return (
    <>
      {back}
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-heading-lg font-semibold">
              <bdi>{name.primary}</bdi>
            </h1>
            <LifecycleBadge value={data.lifecycle} t={t} />
          </div>
          {name.secondary ? (
            <p className="text-ink-secondary">
              <bdi>{name.secondary}</bdi>
            </p>
          ) : null}
        </div>
        {data.can_edit ? (
          <div className="flex flex-wrap gap-2">
            {data.archived ? null : (
              <Button onClick={() => setEditing(true)}>
                <Icon name="edit" />
                {t('client.edit')}
              </Button>
            )}
            <Menu
              label={t('client.more')}
              trigger={
                <Button aria-label={t('client.more')}>
                  <Icon name="chevronDown" />
                </Button>
              }
              items={[
                ...(data.merged_into_id
                  ? []
                  : [
                      {
                        key: 'archive',
                        label: t(data.archived ? 'client.restore' : 'client.archive'),
                        onSelect: () => void toggleArchive(),
                      },
                    ]),
                ...(data.archived
                  ? []
                  : [{ key: 'merge', label: t('client.merge.action'), onSelect: () => setMerging(true) }]),
              ]}
            />
          </div>
        ) : null}
      </header>
      {data.archived ? (
        <p role="status" className="mb-4 rounded-md border border-warning-border bg-warning-bg p-3 text-warning">
          {t(data.merged_into_id ? 'client.mergedNotice' : 'client.archivedNotice')}
        </p>
      ) : null}
      <div className="flex flex-col gap-6">
        <Details company={data} />
        <Contacts company={data} />
        {can('portal.approvals:manage') && has('portal') && !data.merged_into_id ? (
          <PortalUsers company={data} />
        ) : null}
        {can('crm.pipeline:read') ? <Opportunities company={data} /> : null}
        {can('crm.pipeline:read') ? (
          <ActivitiesPanel links={{ company_id: data.id }} canAdd={data.can_edit && !data.archived} />
        ) : null}
      </div>
      {editing ? <CompanyDialog open onOpenChange={setEditing} company={data} /> : null}
      {merging ? <MergeDialog company={data} onClose={() => setMerging(false)} /> : null}
    </>
  );
}

function Opportunities({ company }: { company: Company }) {
  const { t, locale, money } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const list = $api.useQuery('get', '/api/v1/opportunities', {
    params: { query: { 'filter[company_id]': company.id, limit: 100 } },
  });
  const items = list.data?.items ?? [];
  return (
    <section aria-labelledby="client-opportunities" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="client-opportunities" className="text-heading-sm font-semibold">
          {t('opportunity.title')}
        </h2>
        {can('crm.pipeline:manage') && !company.archived ? (
          <Button onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('opportunity.new')}
          </Button>
        ) : null}
      </div>
      {items.length === 0 ? (
        <p className="rounded-lg border border-line bg-surface p-4 text-ink-secondary">{t('opportunity.empty')}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line rounded-lg border border-line bg-surface">
          {items.map((o) => (
            <li key={o.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
              <OpportunityLink id={o.id} name={o.name} />
              <span className="flex items-center gap-3">
                <span className="ns-tabular">{money(o.value_minor, o.currency)}</span>
                <StatusBadge tone={OUTCOME_TONE[o.stage.outcome] ?? 'info'} label={nameIn(o.stage.name, locale)} />
              </span>
            </li>
          ))}
        </ul>
      )}
      {creating ? (
        <OpportunityDialog
          companyId={company.id}
          onClose={(created) => {
            setCreating(false);
            if (created) void navigate({ to: '/opportunities/$opportunityId', params: { opportunityId: created } });
          }}
        />
      ) : null}
    </section>
  );
}

function MergeDialog({ company, onClose }: { company: Company; onClose: () => void }) {
  const { t, locale } = useI18n();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const others = $api.useQuery('get', '/api/v1/companies', { params: { query: { limit: 200 } } });
  const [survivor, setSurvivor] = useState('');
  const [failure, setFailure] = useState<string | null>(null);
  const merge = async () => {
    try {
      await api.POST('/api/v1/companies/{company_id}/merge', {
        params: { path: { company_id: company.id } },
        body: { survivor_id: survivor },
      });
      await queryClient.invalidateQueries();
      onClose();
      void navigate({ to: '/clients/$companyId', params: { companyId: survivor } });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('client.merge.title')}
      description={t('client.merge.body', { name: displayName(company.name, locale).primary })}
    >
      <div className="flex flex-col gap-4">
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <SelectField
          id="merge-survivor"
          label={t('client.merge.into')}
          value={survivor}
          options={[
            { value: '', label: '—' },
            ...(others.data?.items ?? [])
              .filter((c) => c.id !== company.id && c.can_edit)
              .map((c) => ({ value: c.id, label: displayName(c.name, locale).primary })),
          ]}
          onChange={(e) => setSurvivor(e.target.value)}
        />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="danger" disabled={!survivor} onClick={() => void merge()}>
            <Icon name="merge" />
            {t('client.merge.confirm')}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}
