/**
 * Settings: AI (S-74; S1.11 part 1, FR-AI-03; ADR-0015 §3). The assistant is off until the Owner turns it on, after
 * reading where questions and records are processed (the disclosure). The local model keeps everything on this
 * server; Claude is offered only when the server has a key. A monthly limit stops questions with a clear message.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, LoadingState, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';

type Settings = Schemas['AiSettingsOut'];
type Provider = Settings['provider'];

function SettingsForm({ settings, owner, onSaved }: { settings: Settings; owner: boolean; onSaved: () => void }) {
  const { t, date } = useI18n();
  const queryClient = useQueryClient();
  const [enabled, setEnabled] = useState(settings.enabled);
  const [provider, setProvider] = useState<Provider>(settings.provider);
  const [cap, setCap] = useState(settings.monthly_questions == null ? '' : String(settings.monthly_questions));
  const [accepted, setAccepted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const needsDisclosure = enabled && (!settings.enabled || provider !== settings.provider);
  const capValue = cap.trim() === '' ? null : Number(cap);
  const capInvalid = capValue != null && (!Number.isInteger(capValue) || capValue < 0);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (capInvalid) return;
    setBusy(true);
    setFailure(null);
    try {
      await api.PUT('/api/v1/ai/settings', {
        body: { enabled, provider, monthly_questions: capValue, accept_disclosure: accepted },
      });
      setAccepted(false);
      onSaved();
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/ai/settings'] });
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/ai/status'] });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={(e) => void save(e)} className="flex max-w-2xl flex-col gap-5" noValidate>
      {!owner ? (
        <p className="rounded-md border border-line p-3 text-ink-secondary">{t('aiSettings.ownerOnly')}</p>
      ) : null}
      <label htmlFor="ai-enabled" className="flex items-center gap-2 font-medium">
        <input
          id="ai-enabled"
          type="checkbox"
          checked={enabled}
          disabled={!owner}
          onChange={(e) => setEnabled(e.target.checked)}
        />
        {t('aiSettings.enabled')}
      </label>
      <fieldset className="flex flex-col gap-2" disabled={!owner}>
        <legend className="mb-1 font-medium">{t('aiSettings.provider')}</legend>
        {(['local', 'claude'] as const).map((p) => {
          const offered = settings.providers.includes(p);
          return (
            <label key={p} htmlFor={`ai-provider-${p}`} className="flex items-start gap-2">
              <input
                id={`ai-provider-${p}`}
                type="radio"
                name="ai-provider"
                value={p}
                checked={provider === p}
                disabled={!offered}
                onChange={() => setProvider(p)}
                className="mt-1"
              />
              <span className="flex flex-col">
                <span className="font-medium">{t(p === 'claude' ? 'aiSettings.claude' : 'aiSettings.local')}</span>
                <span className="text-sm text-ink-secondary">
                  {t(
                    p === 'claude'
                      ? offered
                        ? 'aiSettings.claudeHint'
                        : 'aiSettings.claudeMissing'
                      : 'aiSettings.localHint',
                  )}
                </span>
              </span>
            </label>
          );
        })}
      </fieldset>
      {needsDisclosure ? (
        <section aria-labelledby="ai-disclosure" className="flex flex-col gap-2 rounded-md border border-line p-4">
          <h2 id="ai-disclosure" className="font-semibold">
            {t('aiSettings.disclosure')}
          </h2>
          <p className="text-ink-secondary">
            {t(provider === 'claude' ? 'aiSettings.disclosure.claude' : 'aiSettings.disclosure.local')}
          </p>
          <p className="text-ink-secondary">{t('aiSettings.disclosure.common')}</p>
          <label htmlFor="ai-accept" className="flex items-center gap-2 font-medium">
            <input id="ai-accept" type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
            {t('aiSettings.accept')}
          </label>
        </section>
      ) : null}
      <TextField
        id="ai-cap"
        label={t('aiSettings.cap')}
        hint={t('aiSettings.capHint', { allowance: settings.allowance })}
        inputMode="numeric"
        value={cap}
        disabled={!owner}
        error={capInvalid ? t('aiSettings.capInvalid') : undefined}
        onChange={(e) => setCap(e.target.value)}
      />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {owner ? (
        <Button
          variant="primary"
          type="submit"
          busy={busy}
          disabled={(needsDisclosure && !accepted) || capInvalid}
          className="self-start"
        >
          {t('common.save')}
        </Button>
      ) : null}
      {settings.changed_by ? (
        <p className="text-sm text-ink-muted">
          {t('aiSettings.changed', {
            name: settings.changed_by,
            date: date(settings.changed_at, { dateStyle: 'medium', timeStyle: 'short' }),
          })}
        </p>
      ) : null}
    </form>
  );
}

function UsageTable() {
  const { t, number, date } = useI18n();
  const usage = $api.useQuery('get', '/api/v1/ai/usage');
  if (!usage.data) return null;
  return (
    <section className="flex flex-col gap-2">
      <h2 id="ai-usage" className="text-heading-sm font-semibold">
        {t('aiSettings.usage')}
      </h2>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-labelledby="ai-usage">
        <table className="w-full min-w-[32rem] border-collapse text-sm">
          <thead>
            <tr className="border-b border-line text-start text-ink-secondary">
              <th scope="col" className="py-2 pe-3 text-start font-medium">
                {t('aiSettings.usage.month')}
              </th>
              <th scope="col" className="py-2 pe-3 text-end font-medium">
                {t('aiSettings.usage.questions')}
              </th>
              <th scope="col" className="py-2 pe-3 text-end font-medium">
                {t('aiSettings.usage.unavailable')}
              </th>
              <th scope="col" className="py-2 pe-3 text-end font-medium">
                {t('aiSettings.usage.people')}
              </th>
              <th scope="col" className="py-2 pe-3 text-end font-medium">
                {t('aiSettings.usage.tokensIn')}
              </th>
              <th scope="col" className="py-2 text-end font-medium">
                {t('aiSettings.usage.tokensOut')}
              </th>
            </tr>
          </thead>
          <tbody>
            {usage.data.map((m) => (
              <tr key={m.month} className="border-b border-line">
                <th scope="row" className="py-2 pe-3 text-start font-normal">
                  {date(`${m.month}-01`, { month: 'long', year: 'numeric' })}
                </th>
                <td className="ns-tabular py-2 pe-3 text-end">{number(m.questions)}</td>
                <td className="ns-tabular py-2 pe-3 text-end">{number(m.unavailable)}</td>
                <td className="ns-tabular py-2 pe-3 text-end">{number(m.people)}</td>
                <td className="ns-tabular py-2 pe-3 text-end">{number(m.input_tokens)}</td>
                <td className="ns-tabular py-2 text-end">{number(m.output_tokens)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

export function AiSettingsPage() {
  const { t, number, date } = useI18n();
  const { state } = useAuth();
  const settings = $api.useQuery('get', '/api/v1/ai/settings');
  const owner = state.status === 'signed-in' && (state.me.membership?.roles ?? []).includes('owner');
  const s = settings.data;
  const [saved, setSaved] = useState(false);
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-2 text-heading-lg font-semibold">{t('aiSettings.title')}</h1>
        <p className="max-w-prose text-ink-secondary">{t('aiSettings.help')}</p>
      </div>
      {s ? (
        <>
          <p className="text-ink-secondary">
            {t(s.enabled ? 'aiSettings.on' : 'aiSettings.off')}
            {s.enabled
              ? ` ${t('aiSettings.thisMonth', { used: number(s.used), cap: number(s.cap), date: date(s.resets_on, { dateStyle: 'long' }) })}`
              : ''}
          </p>
          <SettingsForm
            key={`${s.enabled}${s.provider}${s.monthly_questions ?? ''}${s.changed_at}`}
            settings={s}
            owner={owner}
            onSaved={() => setSaved(true)}
          />
          {saved ? (
            <p role="status" className="text-success">
              {t('aiSettings.saved')}
            </p>
          ) : null}
          <UsageTable />
        </>
      ) : settings.isError ? (
        <ErrorState message={t('state.error.title')} onRetry={() => void settings.refetch()} />
      ) : (
        <LoadingState label={t('aiSettings.title')} />
      )}
    </div>
  );
}
