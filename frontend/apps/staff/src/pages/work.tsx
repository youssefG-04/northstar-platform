/** Home (placeholder until the delivery slices) and Members: the first real DataGrid over a cursor-paged endpoint. */
import { zodResolver } from '@hookform/resolvers/zod';
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  Dialog,
  EmptyState,
  Icon,
  StatusBadge,
  TextField,
  type GridColumn,
  type Tone,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useMemo, useState } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

import { problemMessage } from '../app/forms';

export function HomePage() {
  const { t } = useI18n();
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('home.title')}</h1>
      <div className="rounded-lg border border-line bg-surface">
        <EmptyState title={t('home.empty.title')} body={t('home.empty.body')} />
      </div>
    </>
  );
}

type Membership = Schemas['MembershipOut'];
const STATUS_TONE: Record<string, Tone> = { active: 'success', suspended: 'warning', left: 'neutral' };
const inviteSchema = z.object({ email: z.email('email'), role: z.string().min(1, 'required') });

function InviteDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const templates = $api.useQuery('get', '/api/v1/role-templates', {}, { enabled: open });
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const form = useForm({ resolver: zodResolver(inviteSchema), defaultValues: { email: '', role: 'team_member' } });
  const roles = (templates.data ?? []).filter((r) => !r.privileged && r.member_type === 'staff');
  const submit = form.handleSubmit(async ({ email, role }) => {
    setFailure(null);
    try {
      await api.POST('/api/v1/invitations', { body: { email, roles: [role], member_type: 'staff' } });
      setSentTo(email);
      form.reset();
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={t('invite.title')}>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        {sentTo ? (
          <p role="status" className="rounded-md border border-success-border bg-success-bg p-3 text-success">
            {t('invite.sent', { email: sentTo })}
          </p>
        ) : null}
        {failure ? (
          <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
            {failure}
          </p>
        ) : null}
        <TextField
          id="invite-email"
          label={t('auth.email')}
          type="email"
          required
          error={form.formState.errors.email ? t('form.invalidEmail') : undefined}
          {...form.register('email')}
        />
        <div className="flex flex-col gap-1">
          <label htmlFor="invite-role" className="text-sm font-medium">
            {t('invite.role')}
          </label>
          <select
            id="invite-role"
            className="h-9 rounded-sm border border-input bg-surface px-3 text-ink"
            {...form.register('role')}
          >
            {roles.map((r) => (
              <option key={r.key} value={r.key}>
                {locale === 'ar' ? r.name_ar : r.name_en}
              </option>
            ))}
          </select>
        </div>
        <div className="flex justify-end gap-2">
          <Button onClick={() => onOpenChange(false)}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
            {t('invite.submit')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function MembersPage() {
  const { t, locale } = useI18n();
  const { can } = useAuth();
  const [inviting, setInviting] = useState(false);
  const templates = $api.useQuery('get', '/api/v1/role-templates');
  const members = $api.useInfiniteQuery(
    'get',
    '/api/v1/memberships',
    { params: { query: { limit: 50 } } },
    {
      pageParamName: 'cursor',
      initialPageParam: '', // the server treats an empty cursor as the first page
      getNextPageParam: (page) => page.next_cursor ?? undefined,
      retry: (count, error: unknown) => !(error instanceof ProblemError && error.status < 500) && count < 2,
    },
  );
  const roleName = useMemo(() => {
    const names = new Map((templates.data ?? []).map((r) => [r.key, locale === 'ar' ? r.name_ar : r.name_en]));
    return (key: string) => names.get(key) ?? key;
  }, [templates.data, locale]);
  const columns = useMemo<GridColumn<Membership>[]>(
    () => [
      { id: 'email', header: t('members.col.email'), cell: (m) => <bdi>{m.email}</bdi> },
      { id: 'type', header: t('members.col.type'), cell: (m) => t(`members.type.${m.type}` as MessageKey) },
      {
        id: 'status',
        header: t('members.col.status'),
        cell: (m) => (
          <StatusBadge
            tone={STATUS_TONE[m.status] ?? 'neutral'}
            label={t(`members.status.${m.status}` as MessageKey)}
          />
        ),
      },
      {
        id: 'roles',
        header: t('members.col.roles'),
        cell: (m) => m.roles.map(roleName).join(locale === 'ar' ? '، ' : ', '),
      },
    ],
    [t, roleName, locale],
  );
  // Declared error responses are not in the OpenAPI document yet; the client throws ProblemError at runtime.
  const error: unknown = members.error;
  const status = members.isPending
    ? 'loading'
    : error instanceof ProblemError && (error.status === 403 || error.status === 404)
      ? 'forbidden'
      : members.isError
        ? 'error'
        : 'ready';
  const rows = members.data?.pages.flatMap((p) => p.items);
  return (
    <>
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('members.title')}</h1>
        {can('iam.users:manage') ? (
          <Button variant="primary" onClick={() => setInviting(true)}>
            <Icon name="plus" />
            {t('members.invite')}
          </Button>
        ) : null}
      </div>
      <DataGrid
        label={t('members.title')}
        columns={columns}
        rows={rows}
        getRowId={(m) => m.id}
        status={status}
        error={{
          message: problemMessage(error, t('state.error.title')),
          ...(error instanceof ProblemError && error.requestId ? { requestId: error.requestId } : {}),
        }}
        onRetry={() => void members.refetch()}
        forbiddenWho={t('members.noPermission.who')}
        empty={<EmptyState title={t('members.empty.title')} body={t('members.empty.body')} />}
        hasMore={members.hasNextPage}
        loadingMore={members.isFetchingNextPage}
        onLoadMore={() => void members.fetchNextPage()}
      />
      <InviteDialog open={inviting} onOpenChange={setInviting} />
    </>
  );
}
