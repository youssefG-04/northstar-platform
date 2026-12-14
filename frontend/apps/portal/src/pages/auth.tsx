/** Signing in (with a second factor when the client set one up), and the first visit from an invitation. */
import { api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { Button, TextField } from '@northstar/ui';
import { Link, useNavigate, useSearch } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { useT, type PortalKey } from '../i18n';
import { fieldCodes, problemText } from '../shared';

function Notice({ children }: { children: string }) {
  return (
    <p role="alert" className="mb-4 rounded-md border bg-danger-bg p-3 text-danger">
      {children}
    </p>
  );
}

export function LoginPage() {
  const { t } = useT();
  const { signIn, completeMfa } = useAuth();
  const navigate = useNavigate();
  const { redirect } = useSearch({ from: '/public/login' });
  const [form, setForm] = useState({ email: '', password: '', code: '' });
  const [step, setStep] = useState<'password' | 'code'>('password');
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const done = () => navigate({ to: redirect ?? '/' });

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    setBusy(true);
    try {
      if (step === 'code') {
        const result = await completeMfa(form.code.trim());
        if (result === 'done') await done();
        else setFailure(t('login.codeFailed'));
        return;
      }
      const result = await signIn(form.email.trim(), form.password);
      if (result === 'done') await done();
      else if (result === 'mfa') setStep('code');
      else setFailure(t(result === 'too_many_login_attempts' ? 'login.locked' : 'login.failed'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold text-ink">{t('login.title')}</h1>
      {failure ? <Notice>{failure}</Notice> : null}
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        {step === 'password' ? (
          <>
            <TextField
              id="email"
              label={t('login.email')}
              type="email"
              autoComplete="username"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
            />
            <TextField
              id="password"
              label={t('login.password')}
              type="password"
              autoComplete="current-password"
              required
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
            />
          </>
        ) : (
          <TextField
            id="code"
            label={t('login.code')}
            hint={t('login.codeHint')}
            inputMode="numeric"
            autoComplete="one-time-code"
            required
            value={form.code}
            onChange={(e) => setForm({ ...form, code: e.target.value })}
          />
        )}
        <Button type="submit" variant="primary" busy={busy}>
          {t('login.submit')}
        </Button>
      </form>
    </>
  );
}

const PASSWORD_CODES = new Set([
  'password_too_short',
  'password_too_common',
  'password_entirely_numeric',
  'password_too_similar',
  'password_breached',
]);

export function InvitationPage() {
  const { t } = useT();
  const { state, refresh } = useAuth();
  const navigate = useNavigate();
  const { token } = useSearch({ from: '/public/invitations/accept' });
  const [form, setForm] = useState({ name: '', password: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const here = `/invitations/accept?token=${encodeURIComponent(token ?? '')}`;

  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    setErrors({});
    setBusy(true);
    try {
      await action();
      await refresh();
      await navigate({ to: '/' });
    } catch (error) {
      const codes = fieldCodes(error);
      if (codes.email === 'sign_in_instead') return setFailure(t('invitation.signInInstead'));
      const next: Record<string, string> = {};
      if (codes.name) next.name = t('form.required');
      if (codes.password)
        next.password = t(
          (PASSWORD_CODES.has(codes.password)
            ? `invitation.${codes.password}`
            : 'invitation.password_invalid') as PortalKey,
        );
      setErrors(next);
      if (!Object.keys(next).length)
        setFailure(
          error instanceof ProblemError && error.status === 404
            ? t('invitation.invalid')
            : problemText(error, t('error.title')),
        );
    } finally {
      setBusy(false);
    }
  };

  if (!token) {
    return (
      <>
        <h1 className="mb-4 text-heading-lg font-semibold text-ink">{t('invitation.title')}</h1>
        <Notice>{t('invitation.invalid')}</Notice>
      </>
    );
  }
  if (state.status === 'signed-in') {
    return (
      <>
        <h1 className="mb-4 text-heading-lg font-semibold text-ink">{t('invitation.title')}</h1>
        {failure ? <Notice>{failure}</Notice> : null}
        <p className="mb-6 text-ink-secondary">{t('invitation.joinAs', { email: state.me.identity.email })}</p>
        <Button
          variant="primary"
          busy={busy}
          onClick={() => void run(() => api.POST('/api/v1/invitations/accept', { body: { token } }))}
        >
          {t('invitation.join')}
        </Button>
      </>
    );
  }
  return (
    <>
      <h1 className="mb-2 text-heading-lg font-semibold text-ink">{t('invitation.title')}</h1>
      <p className="mb-6 text-ink-secondary">{t('invitation.body')}</p>
      {failure ? <Notice>{failure}</Notice> : null}
      <form
        noValidate
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void run(() => api.POST('/api/v1/invitations/claim', { body: { token, ...form } }));
        }}
      >
        <TextField
          id="name"
          label={t('invitation.name')}
          autoComplete="name"
          required
          value={form.name}
          error={errors.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
        <TextField
          id="new-password"
          label={t('invitation.password')}
          hint={t('invitation.passwordHint')}
          type="password"
          autoComplete="new-password"
          required
          value={form.password}
          error={errors.password}
          onChange={(e) => setForm({ ...form, password: e.target.value })}
        />
        <Button type="submit" variant="primary" busy={busy}>
          {t('invitation.start')}
        </Button>
      </form>
      <p className="mt-6 text-sm">
        <Link to="/login" search={{ redirect: here }} className="text-brand-text underline">
          {t('invitation.haveLogin')}
        </Link>
      </p>
    </>
  );
}
