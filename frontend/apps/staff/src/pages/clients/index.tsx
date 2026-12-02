/** S-20 Clients index (S0.8 form): search in either language, stage filter, import and export, cursor paging. */
import { $api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, DataGrid, EmptyState, Icon, Menu, SelectField, TextField, type GridColumn } from '@northstar/ui';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useEffect, useMemo, useState } from 'react';

import { problemMessage } from '../../app/forms';
import { CompanyDialog } from './forms';
import { ImportDialog } from './import';
import { displayName, LifecycleBadge, LIFECYCLES, type Company } from './shared';

const route = getRouteApi('/app/clients');

export function ClientsPage() {
  const { t, locale, number } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const { q = '', lifecycle = '' } = route.useSearch();
  const [draft, setDraft] = useState(q);
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState<'companies' | 'contacts' | null>(null);
  const canManage = can('crm.companies:manage');

  const [syncedQ, setSyncedQ] = useState(q);
  if (q !== syncedQ) {
    // The URL changed (back button, "Clear filters"): show its query in the box.
    setSyncedQ(q);
    setDraft(q);
  }
  useEffect(() => {
    if (draft === q) return;
    const timer = setTimeout(
      () =>
        void navigate({
          to: '/clients',
          search: ({ lifecycle: l }) => ({ ...(l ? { lifecycle: l } : {}), ...(draft ? { q: draft } : {}) }),
          replace: true,
        }),
      300,
    );
    return () => clearTimeout(timer);
  }, [draft, q, navigate]);

  const query = { q, 'filter[lifecycle]': lifecycle, limit: 50 };
  const companies = $api.useInfiniteQuery(
    'get',
    '/api/v1/companies',
    { params: { query } },
    {
      pageParamName: 'cursor',
      initialPageParam: '',
      getNextPageParam: (page) => page.next_cursor ?? undefined,
      retry: (count, error: unknown) => !(error instanceof ProblemError && error.status < 500) && count < 2,
    },
  );
  const columns = useMemo<GridColumn<Company>[]>(
    () => [
      {
        id: 'name',
        header: t('clients.col.name'),
        cell: (c) => {
          const name = displayName(c.name, locale);
          return (
            <Link
              to="/clients/$companyId"
              params={{ companyId: c.id }}
              className="font-medium text-brand-text underline-offset-2 hover:underline"
            >
              <bdi>{name.primary}</bdi>
              {name.secondary ? (
                <span className="ms-2 font-normal text-ink-muted">
                  <bdi>{name.secondary}</bdi>
                </span>
              ) : null}
            </Link>
          );
        },
      },
      {
        id: 'lifecycle',
        header: t('clients.col.lifecycle'),
        cell: (c) => <LifecycleBadge value={c.lifecycle} t={t} />,
      },
      { id: 'industry', header: t('clients.col.industry'), cell: (c) => <bdi>{c.industry}</bdi> },
      { id: 'owner', header: t('clients.col.owner'), cell: (c) => <bdi>{c.owner?.name}</bdi> },
      {
        id: 'contacts',
        header: t('clients.col.contacts'),
        align: 'end',
        cell: (c) => <span className="ns-tabular">{number(c.contacts_count)}</span>,
      },
    ],
    [t, locale, number],
  );
  const error: unknown = companies.error;
  const status = companies.isPending
    ? 'loading'
    : error instanceof ProblemError && (error.status === 403 || error.status === 404)
      ? 'forbidden'
      : companies.isError
        ? 'error'
        : 'ready';
  const rows = companies.data?.pages.flatMap((p) => p.items);
  const filtered = Boolean(q || lifecycle);
  const exportQuery = new URLSearchParams({ q, 'filter[lifecycle]': lifecycle, lang: locale }).toString();
  const download = (path: string) => window.location.assign(`${path}?${exportQuery}`);

  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('clients.title')}</h1>
        <div className="flex flex-wrap gap-2">
          {canManage ? (
            <Menu
              label={t('clients.import')}
              trigger={
                <Button>
                  <Icon name="upload" />
                  {t('clients.import')}
                </Button>
              }
              items={[
                { key: 'companies', label: t('clients.import.companies'), onSelect: () => setImporting('companies') },
                { key: 'contacts', label: t('clients.import.contacts'), onSelect: () => setImporting('contacts') },
              ]}
            />
          ) : null}
          <Menu
            label={t('clients.export')}
            trigger={
              <Button>
                <Icon name="download" />
                {t('clients.export')}
              </Button>
            }
            items={[
              {
                key: 'companies',
                label: t('clients.export.companies'),
                onSelect: () => download('/api/v1/companies/export'),
              },
              {
                key: 'contacts',
                label: t('clients.export.contacts'),
                onSelect: () => download('/api/v1/contacts/export'),
              },
            ]}
          />
          {canManage ? (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Icon name="plus" />
              {t('clients.new')}
            </Button>
          ) : null}
        </div>
      </div>
      <search className="mb-4 flex flex-wrap items-start gap-3">
        <TextField
          id="clients-search"
          type="search"
          label={t('clients.search')}
          hint={t('clients.search.hint')}
          className="min-w-0 flex-[1_1_18rem]"
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <SelectField
          id="clients-lifecycle"
          label={t('clients.filter.lifecycle')}
          className="flex-[0_1_12rem]"
          value={lifecycle}
          options={[
            { value: '', label: t('clients.filter.all') },
            ...LIFECYCLES.map((l) => ({ value: l, label: t(`clients.lifecycle.${l}`) })),
          ]}
          onChange={(e) =>
            void navigate({
              to: '/clients',
              search: ({ q: current }) => {
                const value = LIFECYCLES.find((l) => l === e.target.value);
                return { ...(current ? { q: current } : {}), ...(value ? { lifecycle: value } : {}) };
              },
              replace: true,
            })
          }
        />
      </search>
      <DataGrid
        label={t('clients.title')}
        columns={columns}
        rows={rows}
        getRowId={(c) => c.id}
        status={status}
        error={{
          message: problemMessage(error, t('state.error.title')),
          ...(error instanceof ProblemError && error.requestId ? { requestId: error.requestId } : {}),
        }}
        onRetry={() => void companies.refetch()}
        forbiddenWho={t('clients.noPermission.who')}
        empty={
          filtered ? (
            <EmptyState
              variant="no-results"
              onClearFilters={() => void navigate({ to: '/clients', search: {}, replace: true })}
            />
          ) : (
            <EmptyState
              title={t('clients.empty.title')}
              body={t('clients.empty.body')}
              action={
                canManage ? (
                  <Button variant="primary" onClick={() => setCreating(true)}>
                    {t('clients.new')}
                  </Button>
                ) : undefined
              }
            />
          )
        }
        hasMore={companies.hasNextPage}
        loadingMore={companies.isFetchingNextPage}
        onLoadMore={() => void companies.fetchNextPage()}
      />
      {creating ? (
        <CompanyDialog
          open
          onOpenChange={setCreating}
          onSaved={(c) => void navigate({ to: '/clients/$companyId', params: { companyId: c.id } })}
        />
      ) : null}
      <ImportDialog entity={importing} onClose={() => setImporting(null)} />
    </>
  );
}
