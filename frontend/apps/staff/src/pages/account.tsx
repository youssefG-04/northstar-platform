/** Organization choice, invitation acceptance and two-factor set-up: signed in, organization not required yet. */
import { zodResolver } from '@hookform/resolvers/zod';
import { $api, allauth, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, Icon, LoadingState, TextField } from '@northstar/ui';
import { useNavigate, useSearch } from '@tanstack/react-router';
import { useEffect, useState } from 'react';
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

const codeSchema = z.object({ code: z.string().trim().min(6, 'required') });

export function SecurityPage() {
  const { t } = useI18n();
  const { refresh, state } = useAuth();
  const [secret, setSecret] = useState<string | null>(null);
  const [active, setActive] = useState<boolean | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [failed, setFailed] = useState(false);
  const form = useForm({ resolver: zodResolver(codeSchema), defaultValues: { code: '' } });
  const required = state.status === 'signed-in' && state.me.mfa_required;

  useEffect(() => {
    void allauth.totp().then((r) => {
      setActive(r.status === 200);
      const meta = r.meta as { secret?: string } | undefined;
      if (r.status === 404 && meta?.secret) setSecret(meta.secret);
    });
  }, []);

  const submit = form.handleSubmit(async ({ code }) => {
    const result = await allauth.activateTotp(code.replace(/\s/g, ''));
    if (result.status === 200) {
      setActive(true);
      const generated = await allauth.generateRecoveryCodes();
      setCodes(generated.data?.unused_codes ?? null);
      await refresh();
    } else setFailed(true);
  });

  return (
    <>
      <h1 className="mb-4 text-heading-lg font-semibold">{t('auth.mfaSetup.title')}</h1>
      {required ? (
        <p className="mb-4 rounded-md border border-warning-border bg-warning-bg p-3 text-warning">
          {t('auth.mfaSetup.required')}
        </p>
      ) : null}
      {active === null ? <LoadingState rows={2} /> : null}
      {active ? (
        <p role="status" className="mb-4 rounded-md border border-success-border bg-success-bg p-3 text-success">
          {t('auth.mfaSetup.active')}
        </p>
      ) : null}
      {active === false && secret ? (
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <p className="text-ink-secondary">{t('auth.mfaSetup.scan')}</p>
          <div>
            <p className="text-sm font-medium">{t('auth.mfaSetup.secret')}</p>
            <code dir="ltr" className="block break-all rounded-sm bg-subtle p-2 ns-tabular">
              {secret}
            </code>
          </div>
          {failed ? (
            <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
              {t('auth.mfa.invalid')}
            </p>
          ) : null}
          <TextField
            id="code"
            label={t('auth.mfa.code')}
            inputMode="numeric"
            autoComplete="one-time-code"
            dir="ltr"
            required
            error={form.formState.errors.code ? t('form.required') : undefined}
            {...form.register('code')}
          />
          <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
            {t('auth.mfaSetup.submit')}
          </Button>
        </form>
      ) : null}
      {active && !codes ? (
        <Button
          className="mt-4"
          onClick={() => void allauth.recoveryCodes().then((r) => setCodes(r.data?.unused_codes ?? []))}
        >
          {t('auth.recovery.show')}
        </Button>
      ) : null}
      {codes ? (
        <section aria-labelledby="recovery" className="mt-6">
          <h2 id="recovery" className="text-heading-sm font-semibold">
            {t('auth.recovery.title')}
          </h2>
          <p className="my-2 text-ink-secondary">{t('auth.recovery.body')}</p>
          <ul dir="ltr" className="grid grid-cols-2 gap-1 rounded-sm bg-subtle p-3 ns-tabular">
            {codes.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
        </section>
      ) : null}
    </>
  );
}
