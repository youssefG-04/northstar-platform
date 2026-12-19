/** Organization choice and invitation acceptance: signed in, organization not required yet. */
import { zodResolver } from '@hookform/resolvers/zod';
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, Icon, LoadingState, TextField } from '@northstar/ui';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { useState } from 'react';
import { useForm } from 'react-hook-form';
import { z } from 'zod';

const orgSchema = z.object({ name: z.string().trim().min(1, 'required').max(200, 'required') });

export function OrganizationsPage() {
  const { t } = useI18n();
  const { switchOrganization, refresh } = useAuth();
  const navigate = useNavigate();
  const organizations = $api.useQuery('get', '/api/v1/organizations');
  const form = useForm({ resolver: zodResolver(orgSchema), defaultValues: { name: '' } });
  const submit = form.handleSubmit(async ({ name }) => {
    await api.POST('/api/v1/organizations', { body: { name } });
    await refresh();
    await navigate({ to: '/onboarding' }); // a new organization starts with the setup wizard (S-02, journey J1)
  });
  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="choose">
        <h1 id="choose" className="mb-4 text-heading-lg font-semibold">
          {t('orgs.title')}
        </h1>
        {organizations.isPending ? <LoadingState rows={2} /> : null}
        {organizations.isError ? <ErrorState onRetry={() => void organizations.refetch()} /> : null}
        {organizations.data?.length === 0 ? <p className="text-ink-secondary">{t('orgs.none')}</p> : null}
        <ul className="flex flex-col gap-2">
          {organizations.data?.map((o) => (
            <li key={o.organization_id}>
              <Button
                className="w-full justify-between"
                onClick={() => void switchOrganization(o.organization_id).then(() => navigate({ to: '/' }))}
              >
                <bdi>{o.organization_name}</bdi>
                <Icon name="chevronNext" />
              </Button>
            </li>
          ))}
        </ul>
      </section>
      <section aria-labelledby="create" className="border-t border-line pt-6">
        <h2 id="create" className="mb-4 text-heading-md font-semibold">
          {t('orgs.create.title')}
        </h2>
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <TextField
            id="name"
            label={t('orgs.create.name')}
            required
            error={form.formState.errors.name ? t('form.required') : undefined}
            {...form.register('name')}
          />
          <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
            {t('orgs.create.submit')}
          </Button>
        </form>
      </section>
    </div>
  );
}

export function AcceptInvitationPage() {
  const { t } = useI18n();
  const { refresh } = useAuth();
  const navigate = useNavigate();
  const { token } = useSearch({ from: '/signed-in/invitations/accept' });
  const [failed, setFailed] = useState(false);
  const accept = async () => {
    try {
      await api.POST('/api/v1/invitations/accept', { body: { token: token ?? '' } });
      await refresh();
      await navigate({ to: '/' });
    } catch (error) {
      if (error instanceof ProblemError) setFailed(true);
      else throw error;
    }
  };
  return (
    <>
      <h1 className="mb-4 text-heading-lg font-semibold">{t('invitation.title')}</h1>
      {failed || !token ? (
        <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
          {t('invitation.invalid')}
        </p>
      ) : (
        <Button variant="primary" onClick={() => void accept()}>
          {t('invitation.accept')}
        </Button>
      )}
    </>
  );
}
