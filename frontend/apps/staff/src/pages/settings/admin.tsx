/**
 * Settings: administration (S-75; S1.12). Part 1: the subscription. The plan, its status and end date, what it
 * includes, and seats and storage used against the plan. Plans are set by Northstar during the pilot (R1), so the
 * page only reads; the organization's export and support access join it in later parts.
 */
import { $api, type Schemas } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { ErrorState, LoadingState } from '@northstar/ui';

type Subscription = Schemas['SubscriptionOut'];
const GB = 1024 ** 3;

function Usage({
  label,
  used,
  total,
  format,
}: {
  label: string;
  used: number;
  total: number;
  format: (n: number) => string;
}) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col gap-1">
      <dt className="font-medium">{label}</dt>
      <dd className="flex flex-col gap-1">
        <span className="ns-tabular">{t('admin.usage', { used: format(used), total: format(total) })}</span>
        <meter
          className="h-2 w-full max-w-sm"
          min={0}
          max={total || 1}
          value={Math.min(used, total || 1)}
          high={(total || 1) * 0.9}
          aria-label={label}
        />
      </dd>
    </div>
  );
}

function SubscriptionSection({ s }: { s: Subscription }) {
  const { t, number, date } = useI18n();
  const gigabytes = (bytes: number) =>
    number(bytes / GB, { style: 'unit', unit: 'gigabyte', maximumFractionDigits: bytes < GB ? 2 : 1 });
  return (
    <section aria-labelledby="admin-subscription" className="flex max-w-3xl flex-col gap-4">
      <h2 id="admin-subscription" className="text-heading-sm font-semibold">
        {t('admin.subscription')}
      </h2>
      <dl className="grid gap-4 sm:grid-cols-2">
        <div className="flex flex-col gap-1">
          <dt className="font-medium">{t('admin.plan')}</dt>
          <dd>
            {s.plan === 'pilot' ? t('admin.plan.pilot') : s.plan}
            {' · '}
            {t(s.status === 'trial' ? 'admin.status.trial' : 'admin.status.active')}
            {s.ends_on ? ` · ${t('admin.endsOn', { date: date(s.ends_on, { dateStyle: 'long' }) })}` : ''}
          </dd>
        </div>
        <div className="flex flex-col gap-1">
          <dt className="font-medium">{t('admin.features')}</dt>
          <dd>
            <ul className="flex flex-col gap-1">
              {(['ai', 'portal'] as const).map((f) => (
                <li key={f}>
                  {t(f === 'ai' ? 'admin.feature.ai' : 'admin.feature.portal')}
                  {': '}
                  {t(s.features.includes(f) ? 'admin.included' : 'admin.notIncluded')}
                </li>
              ))}
            </ul>
          </dd>
        </div>
        <Usage label={t('admin.seats')} used={s.seats_used} total={s.seats} format={(n) => number(n)} />
        <Usage label={t('admin.storage')} used={s.storage_used} total={s.storage_bytes} format={gigabytes} />
      </dl>
      <p className="max-w-prose text-sm text-ink-muted">{t('admin.byHand')}</p>
    </section>
  );
}

export function AdminSettingsPage() {
  const { t } = useI18n();
  const subscription = $api.useQuery('get', '/api/v1/subscription');
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h1 className="mb-2 text-heading-lg font-semibold">{t('admin.title')}</h1>
        <p className="max-w-prose text-ink-secondary">{t('admin.help')}</p>
      </div>
      {subscription.data ? (
        <SubscriptionSection s={subscription.data} />
      ) : subscription.isError ? (
        <ErrorState message={t('state.error.title')} onRetry={() => void subscription.refetch()} />
      ) : (
        <LoadingState label={t('admin.title')} />
      )}
    </div>
  );
}
