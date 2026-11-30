/** Sign-in, second factor, sign-up, e-mail verification and password reset (allauth headless; ADR-0013). */
import { zodResolver } from '@hookform/resolvers/zod';
import { allauth } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, FormErrorSummary, TextField } from '@northstar/ui';
import { Link, useNavigate, useParams, useSearch } from '@tanstack/react-router';
import { useEffect, useState, type ReactNode } from 'react';
import { useForm, type FieldErrors } from 'react-hook-form';
import { z } from 'zod';

import { allauthFieldErrors } from '../app/forms';

const credentials = z.object({ email: z.email('email'), password: z.string().min(1, 'required') });
const newAccount = z.object({ email: z.email('email'), password: z.string().min(12, 'password') });
const emailOnly = z.object({ email: z.email('email') });
const newPassword = z.object({ password: z.string().min(12, 'password') });
const codeOnly = z.object({ code: z.string().trim().min(1, 'required') });

function useFieldMessage() {
  const { t } = useI18n();
  return (code: string | undefined) =>
    code === 'email' ? t('form.invalidEmail') : code === 'password' ? t('form.passwordTooShort') : t('form.required');
}

function summary<T extends Record<string, unknown>>(errors: FieldErrors<T>, message: (code?: string) => string) {
  return Object.entries(errors).map(([field, error]) => ({
    fieldId: field,
    message: message((error as { message?: string } | undefined)?.message),
  }));
}

function Heading({ children }: { children: ReactNode }) {
  return <h1 className="mb-6 text-heading-lg font-semibold text-ink">{children}</h1>;
}

function Notice({ tone = 'info', children }: { tone?: 'info' | 'danger' | 'success'; children: ReactNode }) {
  const classes = {
    info: 'bg-info-bg text-info',
    danger: 'bg-danger-bg text-danger',
    success: 'bg-success-bg text-success',
  };
  return (
    <p role={tone === 'danger' ? 'alert' : 'status'} className={`mb-4 rounded-md border p-3 ${classes[tone]}`}>
      {children}
    </p>
  );
}

export function LoginPage() {
  const { t } = useI18n();
  const { signIn } = useAuth();
  const navigate = useNavigate();
  const search = useSearch({ from: '/public/account/login' });
  const message = useFieldMessage();
  const [failure, setFailure] = useState<string | null>(null);
  const form = useForm({ resolver: zodResolver(credentials), defaultValues: { email: '', password: '' } });
  const errors = form.formState.errors;

  const submit = form.handleSubmit(async ({ email, password }) => {
    setFailure(null);
    const result = await signIn(email, password);
    if (result === 'done') await navigate({ to: search.redirect ?? '/' });
    else if (result === 'mfa') await navigate({ to: '/account/mfa', search: { redirect: search.redirect } });
    else if (result === 'too_many_login_attempts') setFailure(t('auth.login.locked'));
    else if (result === 'flow.verify_email') setFailure(t('auth.login.unverified'));
    else setFailure(t('auth.login.failed'));
  });

  return (
    <>
      <Heading>{t('auth.login.title')}</Heading>
      {failure ? <Notice tone="danger">{failure}</Notice> : null}
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <FormErrorSummary items={form.formState.isSubmitted ? summary(errors, message) : []} />
        <TextField
          id="email"
          label={t('auth.email')}
          type="email"
          autoComplete="username"
          required
          error={errors.email ? message(errors.email.message) : undefined}
          {...form.register('email')}
        />
        <TextField
          id="password"
          label={t('auth.password')}
          type="password"
          autoComplete="current-password"
          required
          error={errors.password ? message(errors.password.message) : undefined}
          {...form.register('password')}
        />
        <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
          {t('auth.login.submit')}
        </Button>
      </form>
      <div className="mt-6 flex flex-wrap justify-between gap-2 text-sm">
        <Link to="/account/password/forgot" className="text-brand-text underline">
          {t('auth.login.forgot')}
        </Link>
        <Link to="/account/signup" className="text-brand-text underline">
          {t('auth.login.signup')}
        </Link>
      </div>
    </>
  );
}

export function MfaPage() {
  const { t } = useI18n();
  const { completeMfa } = useAuth();
  const navigate = useNavigate();
  const search = useSearch({ from: '/public/account/mfa' });
  const [failure, setFailure] = useState(false);
  const form = useForm({ resolver: zodResolver(codeOnly), defaultValues: { code: '' } });
  const submit = form.handleSubmit(async ({ code }) => {
    const result = await completeMfa(code.replace(/\s/g, ''));
    if (result === 'done') await navigate({ to: search.redirect ?? '/' });
    else setFailure(true);
  });
  return (
    <>
      <Heading>{t('auth.mfa.title')}</Heading>
      <p className="mb-4 text-ink-secondary">{t('auth.mfa.body')}</p>
      {failure ? <Notice tone="danger">{t('auth.mfa.invalid')}</Notice> : null}
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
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
          {t('auth.mfa.submit')}
        </Button>
      </form>
      <BackToLogin />
    </>
  );
}

function BackToLogin() {
  const { t } = useI18n();
  return (
    <p className="mt-6 text-sm">
      <Link to="/account/login" search={{ redirect: undefined }} className="text-brand-text underline">
        {t('auth.backToLogin')}
      </Link>
    </p>
  );
}

export function SignupPage() {
  const { t } = useI18n();
  const message = useFieldMessage();
  const [done, setDone] = useState(false);
  const [serverErrors, setServerErrors] = useState<Record<string, string>>({});
  const form = useForm({ resolver: zodResolver(newAccount), defaultValues: { email: '', password: '' } });
  const errors = form.formState.errors;
  const submit = form.handleSubmit(async ({ email, password }) => {
    const result = await allauth.signup(email, password);
    if (result.status === 200 || result.status === 401) setDone(true);
    else setServerErrors(allauthFieldErrors(result.errors));
  });
  if (done) {
    return (
      <>
        <Heading>{t('auth.signup.title')}</Heading>
        <Notice tone="success">{t('auth.signup.checkEmail')}</Notice>
        <BackToLogin />
      </>
    );
  }
  return (
    <>
      <Heading>{t('auth.signup.title')}</Heading>
      {serverErrors.form ? <Notice tone="danger">{serverErrors.form}</Notice> : null}
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <FormErrorSummary items={form.formState.isSubmitted ? summary(errors, message) : []} />
        <TextField
          id="email"
          label={t('auth.email')}
          type="email"
          autoComplete="email"
          required
          error={errors.email ? message(errors.email.message) : serverErrors.email}
          {...form.register('email')}
        />
        <TextField
          id="password"
          label={t('auth.password')}
          type="password"
          autoComplete="new-password"
          required
          hint={t('auth.passwordHint')}
          error={errors.password ? message(errors.password.message) : serverErrors.password}
          {...form.register('password')}
        />
        <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
          {t('auth.signup.submit')}
        </Button>
      </form>
      <p className="mt-6 text-sm">
        <Link to="/account/login" search={{ redirect: undefined }} className="text-brand-text underline">
          {t('auth.signup.haveAccount')}
        </Link>
      </p>
    </>
  );
}

export function VerifyEmailPage() {
  const { t } = useI18n();
  const { key } = useParams({ from: '/public/account/verify-email/$key' });
  const [state, setState] = useState<'working' | 'ok' | 'failed'>('working');
  useEffect(() => {
    void allauth.verifyEmail(key).then((r) => setState(r.status === 200 || r.status === 401 ? 'ok' : 'failed'));
  }, [key]);
  return (
    <>
      <Heading>{t('auth.verify.title')}</Heading>
      {state === 'working' ? <Notice>{t('auth.verify.working')}</Notice> : null}
      {state === 'ok' ? <Notice tone="success">{t('auth.verify.success')}</Notice> : null}
      {state === 'failed' ? <Notice tone="danger">{t('auth.verify.failed')}</Notice> : null}
      <BackToLogin />
    </>
  );
}

export function ForgotPasswordPage() {
  const { t } = useI18n();
  const message = useFieldMessage();
  const [sent, setSent] = useState(false);
  const form = useForm({ resolver: zodResolver(emailOnly), defaultValues: { email: '' } });
  const submit = form.handleSubmit(async ({ email }) => {
    await allauth.requestPasswordReset(email);
    setSent(true); // the same answer whether or not the address has an account (ST-AUTHN-03)
  });
  return (
    <>
      <Heading>{t('auth.forgot.title')}</Heading>
      {sent ? (
        <Notice tone="success">{t('auth.forgot.sent')}</Notice>
      ) : (
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <p className="text-ink-secondary">{t('auth.forgot.body')}</p>
          <TextField
            id="email"
            label={t('auth.email')}
            type="email"
            autoComplete="email"
            required
            error={form.formState.errors.email ? message(form.formState.errors.email.message) : undefined}
            {...form.register('email')}
          />
          <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
            {t('auth.forgot.submit')}
          </Button>
        </form>
      )}
      <BackToLogin />
    </>
  );
}

export function ResetPasswordPage() {
  const { t } = useI18n();
  const message = useFieldMessage();
  const { key } = useParams({ from: '/public/account/password/reset/$key' });
  const [state, setState] = useState<'form' | 'done' | 'invalid'>('form');
  const [serverError, setServerError] = useState<string | undefined>();
  const form = useForm({ resolver: zodResolver(newPassword), defaultValues: { password: '' } });
  const submit = form.handleSubmit(async ({ password }) => {
    const result = await allauth.resetPassword(key, password);
    if (result.status === 200 || result.status === 401) setState('done');
    else {
      const errors = allauthFieldErrors(result.errors);
      if (errors.password) setServerError(errors.password);
      else setState('invalid');
    }
  });
  return (
    <>
      <Heading>{t('auth.reset.title')}</Heading>
      {state === 'done' ? <Notice tone="success">{t('auth.reset.done')}</Notice> : null}
      {state === 'invalid' ? <Notice tone="danger">{t('auth.reset.invalid')}</Notice> : null}
      {state === 'form' ? (
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <TextField
            id="password"
            label={t('auth.reset.newPassword')}
            type="password"
            autoComplete="new-password"
            required
            hint={t('auth.passwordHint')}
            error={form.formState.errors.password ? message(form.formState.errors.password.message) : serverError}
            {...form.register('password')}
          />
          <Button type="submit" variant="primary" busy={form.formState.isSubmitting}>
            {t('auth.reset.submit')}
          </Button>
        </form>
      ) : null}
      <BackToLogin />
    </>
  );
}
