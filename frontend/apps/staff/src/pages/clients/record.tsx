/**
 * S-21 Client record, S0.8 form: header, details and contacts. The Work, Money, Results, Activity and Files tabs of
 * Client 360 arrive with their modules (R1/R2).
 */
import { $api, ProblemError } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  EmptyState,
  ErrorState,
  Icon,
  LoadingState,
  NoPermissionState,
  type GridColumn,
} from '@northstar/ui';
import { getRouteApi, Link } from '@tanstack/react-router';
import { useMemo, useState, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { CompanyDialog, ContactDialog } from './forms';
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
          <Button onClick={() => setEditing(true)}>
            <Icon name="edit" />
            {t('client.edit')}
          </Button>
        ) : null}
      </header>
      <div className="flex flex-col gap-6">
        <Details company={data} />
        <Contacts company={data} />
      </div>
      {editing ? <CompanyDialog open onOpenChange={setEditing} company={data} /> : null}
    </>
  );
}
