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

interface ClientsSearch {
  q?: string;
  lifecycle?: (typeof LIFECYCLES)[number];
  team?: string;
}

/** The next URL search: the current filters with a change, empty values dropped. */
function nextSearch(current: ClientsSearch, change: ClientsSearch & Record<string, unknown>): ClientsSearch {
  const merged: Record<string, unknown> = { q: current.q, lifecycle: current.lifecycle, team: current.team, ...change };
  return Object.fromEntries(Object.entries(merged).filter(([, v]) => v !== undefined && v !== '')) as ClientsSearch;
}

export function ClientsPage() {
  const { t, locale, number } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const { q = '', lifecycle = '', team = '' } = route.useSearch();
  const [draft, setDraft] = useState(q);
  const [creating, setCreating] = useState(false);
  const [importing, setImporting] = useState<'companies' | 'contacts' | null>(null);
  const canManage = can('crm.companies:manage');
  const canExport = can('crm.export:manage');
  const units = $api.useQuery('get', '/api/v1/org/units');
  const teams = (units.data ?? []).filter((u) => u.full && u.kind !== 'department');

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
          search: (current) => nextSearch(current, { q: draft }),
          replace: true,
        }),
      300,
    );
    return () => clearTimeout(timer);
  }, [draft, q, navigate]);

  const query = { q, 'filter[lifecycle]': lifecycle, ...(team ? { 'filter[team_id]': team } : {}), limit: 50 };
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
      {
        id: 'team',
        header: t('clients.col.team'),
        cell: (c) => (c.team ? <bdi>{displayName(c.team.name, locale).primary}</bdi> : ''),
      },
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
  const filtered = Boolean(q || lifecycle || team);
  const exportQuery = new URLSearchParams({ q, 'filter[lifecycle]': lifecycle, lang: locale }).toString();
  void team; // the export follows search and stage; the team narrows only the screen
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
          {canExport ? (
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
          ) : null}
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
              search: (current) => {
                const value = LIFECYCLES.find((l) => l === e.target.value);
                return nextSearch(current, value ? { lifecycle: value } : { lifecycle: '' as never });
              },
              replace: true,
            })
          }
        />
        {teams.length ? (
          <SelectField
            id="clients-team"
            label={t('clients.filter.team')}
            className="flex-[0_1_12rem]"
            value={team}
            options={[
              { value: '', label: t('clients.filter.allTeams') },
              ...teams.map((u) => ({
                value: u.id,
                label: displayName({ en: u.name_en, ar: u.name_ar }, locale).primary,
              })),
            ]}
            onChange={(e) =>
              void navigate({
                to: '/clients',
                search: (current) => nextSearch(current, { team: e.target.value }),
                replace: true,
              })
            }
          />
        ) : null}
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
