/** The client's decision page (S1.4, until the client portal exists): a proposal or change order behind a single-use
 * link. No sign-in; the token is the credential. The signer's typed name is recorded with time and address (L-8). */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, Icon, LoadingState, TextAreaField, TextField } from '@northstar/ui';
import { getRouteApi } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../app/forms';

const route = getRouteApi('/public/decide/$token');

export function DecisionPage() {
  const { t, money, date, number } = useI18n();
  const { token } = route.useParams();
  const query = $api.useQuery(
    'get',
    '/api/v1/public/decisions/{token}',
    { params: { path: { token } } },
    { retry: false, staleTime: Infinity },
  );
  const [name, setName] = useState('');
  const [comment, setComment] = useState('');
  const [errors, setErrors] = useState<{ name?: string; comment?: string }>({});
  const [failure, setFailure] = useState<string | null>(null);
  const [done, setDone] = useState<'accepted' | 'declined' | null>(null);
  const error: unknown = query.error;
  if (done)
    return (
      <section className="mx-auto flex max-w-xl flex-col gap-3" aria-live="polite">
        <h1 className="text-heading-lg font-semibold">{t('decide.thanks')}</h1>
        <p>{t(done === 'accepted' ? 'decide.acceptedNote' : 'decide.declinedNote')}</p>
      </section>
    );
  if (query.isPending) return <LoadingState />;
  if (error instanceof ProblemError && error.status === 404)
    return (
      <section className="mx-auto flex max-w-xl flex-col gap-3">
        <h1 className="text-heading-lg font-semibold">{t('decide.unavailable')}</h1>
        <p>{t('decide.unavailableHelp')}</p>
      </section>
    );
  if (query.isError || !query.data)
    return <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void query.refetch()} />;
  const d = query.data;
  const decide = async (accept: boolean, event?: FormEvent) => {
    event?.preventDefault();
    const missing = {
      ...(name.trim() ? {} : { name: t('form.required') }),
      ...(accept || comment.trim() ? {} : { comment: t('decide.reasonRequired') }),
    };
    setErrors(missing);
    if (Object.keys(missing).length) return;
    try {
      await api.POST('/api/v1/public/decisions/{token}', {
        params: { path: { token } },
        body: { accept, name, comment },
      });
      setDone(accept ? 'accepted' : 'declined');
    } catch (err) {
      setFailure(problemMessage(err, t('state.error.title')));
    }
  };
  const kind = d.kind === 'proposal' ? t('decide.proposal') : t('decide.changeOrder');
  return (
    <article className="mx-auto flex w-full max-w-3xl flex-col gap-6">
      <header className="flex flex-col gap-1">
        <p className="text-ink-secondary">
          <bdi>{d.organization_name}</bdi> · {kind}
        </p>
        <h1 className="text-heading-lg font-semibold">
          <bdi>{d.title}</bdi>
        </h1>
        <p className="text-ink-secondary">
          <bdi className="ns-code">{d.number}</bdi> · <bdi>{d.client_name}</bdi>
          {d.valid_until ? ` · ${t('decide.validUntil', { date: date(d.valid_until) })}` : ''}
        </p>
      </header>
      <table className="w-full">
        <caption className="sr-only">{kind}</caption>
        <thead>
          <tr className="border-b border-line text-sm text-ink-muted">
            <th scope="col" className="py-2 text-start font-medium">
              {t('commercial.lines.service')}
            </th>
            <th scope="col" className="py-2 text-end font-medium">
              {t('commercial.lines.quantity')}
            </th>
            <th scope="col" className="py-2 text-end font-medium">
              {t('commercial.lines.total')}
            </th>
          </tr>
        </thead>
        <tbody>
          {d.lines.map((l, i) => (
            <tr key={i} className="border-b border-line">
              <td className="py-2">
                <bdi>{l.description}</bdi>
              </td>
              <td className="ns-tabular py-2 text-end">{number(Number(l.quantity), { maximumFractionDigits: 3 })}</td>
              <td className="ns-tabular py-2 text-end">{money(l.total_minor, d.currency)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row" colSpan={2} className="py-2 text-start">
              {t('commercial.total')}
            </th>
            <td className="ns-tabular py-2 text-end font-semibold">{money(d.total_minor, d.currency)}</td>
          </tr>
        </tfoot>
      </table>
      <a
        className="inline-flex h-10 items-center gap-2 self-start rounded-md border border-input px-4 font-medium hover:bg-hover"
        href={`/api/v1/public/decisions/${token}/pdf`}
        target="_blank"
        rel="noopener noreferrer"
      >
        <Icon name="download" />
        {t('decide.pdf')}
      </a>
      <form
        onSubmit={(e) => void decide(true, e)}
        className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5"
        noValidate
      >
        <h2 className="text-heading-sm font-semibold">{t('decide.yourDecision')}</h2>
        <TextField
          id="decide-name"
          label={t('decide.name')}
          required
          autoComplete="name"
          value={name}
          error={errors.name}
          onChange={(e) => setName(e.target.value)}
        />
        <TextAreaField
          id="decide-comment"
          label={t('decide.comment')}
          value={comment}
          error={errors.comment}
          onChange={(e) => setComment(e.target.value)}
        />
        <p className="text-sm text-ink-muted">{t('decide.evidence')}</p>
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={() => void decide(false)}>{t('decide.decline')}</Button>
          <Button variant="primary" type="submit">
            <Icon name="check" />
            {t('decide.accept')}
          </Button>
        </div>
      </form>
    </article>
  );
}
