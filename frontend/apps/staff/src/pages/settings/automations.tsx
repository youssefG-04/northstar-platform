/**
 * Settings: automations (S-74; S1.11 part 4, FR-AUT-01). The built-in automations run every day and only tell the
 * person who can act, in the app and by e-mail; they never change a record. Each says what it watches and who hears
 * it, and can be turned off. A change saves at once.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { ErrorState, LoadingState } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { problemMessage } from '../../app/forms';

type Automation = Schemas['AutomationOut'];

function Row({ automation, onSaved }: { automation: Automation; onSaved: (on: boolean) => void }) {
  const { t, date } = useI18n();
  const queryClient = useQueryClient();
  const [on, setOn] = useState(automation.enabled); // shown at once; put back if saving fails
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const id = `automation-${automation.key}`;

  const change = async (enabled: boolean) => {
    setOn(enabled);
    setBusy(true);
    setFailure(null);
    try {
      await api.PUT('/api/v1/automations/{key}', { params: { path: { key: automation.key } }, body: { enabled } });
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/automations'] });
      onSaved(enabled);
    } catch (error) {
      setOn(!enabled);
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <li className="flex flex-col gap-1 border-b border-line py-4 last:border-b-0">
      <label htmlFor={id} className="flex items-center gap-2 font-medium">
        <input
          id={id}
          type="checkbox"
          checked={on}
          disabled={busy}
          aria-describedby={`${id}-what ${id}-who`}
          onChange={(e) => void change(e.target.checked)}
        />
        {t(`automations.${automation.key}`)}
      </label>
      <p id={`${id}-what`} className="ps-6 text-ink-secondary">
        {t(`automations.${automation.key}.what`)}
      </p>
      <p id={`${id}-who`} className="ps-6 text-sm text-ink-muted">
        {t(`automations.${automation.key}.who`)}
      </p>
      {automation.changed_by ? (
        <p className="ps-6 text-sm text-ink-muted">
          {t(automation.enabled ? 'automations.turnedOn' : 'automations.turnedOff', {
            name: automation.changed_by,
            date: date(automation.changed_at, { dateStyle: 'medium', timeStyle: 'short' }),
          })}
        </p>
      ) : null}
      {failure ? (
        <p role="alert" className="ps-6 text-danger">
          {failure}
        </p>
      ) : null}
    </li>
  );
}

export function AutomationsSettingsPage() {
  const { t } = useI18n();
  const list = $api.useQuery('get', '/api/v1/automations');
  const [saved, setSaved] = useState<{ key: Automation['key']; on: boolean } | null>(null);
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-2 text-heading-lg font-semibold">{t('automations.title')}</h1>
        <p className="max-w-prose text-ink-secondary">{t('automations.help')}</p>
      </div>
      {list.data ? (
        <>
          <ul className="flex max-w-3xl flex-col" aria-label={t('automations.title')}>
            {list.data.map((a) => (
              <Row key={a.key} automation={a} onSaved={(on) => setSaved({ key: a.key, on })} />
            ))}
          </ul>
          <p role="status" className="text-success">
            {saved
              ? t(saved.on ? 'automations.savedOn' : 'automations.savedOff', {
                  name: t(`automations.${saved.key}`),
                })
              : ''}
          </p>
        </>
      ) : list.isError ? (
        <ErrorState message={t('state.error.title')} onRetry={() => void list.refetch()} />
      ) : (
        <LoadingState label={t('automations.title')} />
      )}
    </div>
  );
}
