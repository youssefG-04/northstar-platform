/**
 * The client's portal users (S1.9, FR-POR-02): invite people from the client, who will see only this client (SOD-8),
 * and end their access at once.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, DataGrid, EmptyState, Icon, StatusBadge, TextField, type GridColumn, type Tone } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { type Company } from './shared';

type PortalUser = Schemas['PortalUserOut'];

const TONES: Record<PortalUser['status'], Tone> = { active: 'success', invited: 'info', expired: 'neutral' };

export function PortalUsers({ company }: { company: Company }) {
  const { t, date } = useI18n();
  const queryClient = useQueryClient();
  const [email, setEmail] = useState('');
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const path = { params: { path: { company_id: company.id } } };
  const users = $api.useQuery('get', '/api/v1/companies/{company_id}/portal-users', path);
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      setErrors({});
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/companies/{company_id}/portal-users'] });
      return true;
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
      return false;
    }
  };
  const invite = async (event: FormEvent) => {
    event.preventDefault();
    if (await run(() => api.POST('/api/v1/companies/{company_id}/portal-users', { ...path, body: { email } })))
      setEmail('');
  };
  const columns: GridColumn<PortalUser>[] = [
    {
      id: 'who',
      header: t('portalUsers.person'),
      cell: (u) => (
        <span className="flex flex-col">
          {u.name ? <bdi className="font-medium">{u.name}</bdi> : null}
          <span dir="ltr" className="text-sm text-ink-secondary">
            {u.email}
          </span>
        </span>
      ),
    },
    {
      id: 'status',
      header: t('portalUsers.status'),
      cell: (u) => <StatusBadge tone={TONES[u.status]} label={t(`portalUsers.status.${u.status}` as MessageKey)} />,
    },
    { id: 'since', header: t('portalUsers.since'), cell: (u) => date(u.created_at) },
    {
      id: 'actions',
      header: '',
      align: 'end',
      cell: (u) => (
        <Button
          variant="ghost"
          compact
          aria-label={t('portalUsers.remove', { email: u.email })}
          onClick={() =>
            void run(() =>
              api.DELETE('/api/v1/companies/{company_id}/portal-users/{user_id}', {
                params: { path: { company_id: company.id, user_id: u.id } },
              }),
            )
          }
        >
          <Icon name="close" />
        </Button>
      ),
    },
  ];
  const error: unknown = users.error;
  return (
    <section aria-labelledby="client-portal-users" className="flex flex-col gap-3">
      <h2 id="client-portal-users" className="text-heading-sm font-semibold">
        {t('portalUsers.title')}
      </h2>
      <p className="text-sm text-ink-secondary">{t('portalUsers.help')}</p>
      <DataGrid
        label={t('portalUsers.title')}
        columns={columns}
        rows={users.data}
        getRowId={(u) => u.id}
        status={users.isPending ? 'loading' : users.isError ? 'error' : 'ready'}
        error={{ message: problemMessage(error, t('state.error.title')) }}
        onRetry={() => void users.refetch()}
        empty={<EmptyState title={t('portalUsers.empty.title')} body={t('portalUsers.empty.body')} />}
      />
      {company.archived ? null : (
        <form onSubmit={(e) => void invite(e)} className="flex flex-wrap items-end gap-2" noValidate>
          <div className="min-w-64 flex-1">
            <TextField
              id="portal-invite-email"
              type="email"
              label={t('portalUsers.email')}
              value={email}
              error={errors.email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <Button type="submit">
            <Icon name="plus" />
            {t('portalUsers.invite')}
          </Button>
        </form>
      )}
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
    </section>
  );
}
