/**
 * Settings: administration (S-75; S1.12).
 * - Part 1, the subscription: the plan, its status and end date, what it includes, and seats and storage used.
 *   Plans are set by Northstar during the pilot (R1), so this only reads.
 * - Part 2, the organization's export (FR-TEN-05, N-20): for the Owner only. Preparing and downloading both ask for
 *   the password when the last sign-in is not recent (step-up); the download link lives for minutes.
 * - Part 3, support access (FR-IAM-06, SOD-7): requests from Northstar support, approved by an Owner (step-up),
 *   declined or ended at any time, with every page the operator read.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, LoadingState } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { problemMessage } from '../../app/forms';
import { useStepUp } from '../../app/step-up';

type Subscription = Schemas['SubscriptionOut'];
type Export = Schemas['ExportOut'];
type Access = Schemas['SupportAccessOut'];
const GB = 1024 ** 3;
const EXPORT = 'data.export_org:manage';
const STATUS = {
  queued: 'admin.export.status.queued',
  running: 'admin.export.status.running',
  ready: 'admin.export.status.ready',
  failed: 'admin.export.status.failed',
  expired: 'admin.export.status.expired',
} as const;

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

function ExportRow({ e, onFailure }: { e: Export; onFailure: (message: string) => void }) {
  const { t, number, date } = useI18n();
  const stepUp = useStepUp();
  const [busy, setBusy] = useState(false);
  const requested = date(e.requested_at, { dateStyle: 'medium', timeStyle: 'short' });
  const download = async () => {
    setBusy(true);
    try {
      const link = await stepUp(() =>
        api.POST('/api/v1/organization/exports/{export_id}/download', { params: { path: { export_id: e.id } } }),
      );
      if (link.data) window.location.assign(link.data.url);
    } catch (error) {
      onFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="flex flex-wrap items-center justify-between gap-3 border-b border-line py-3 last:border-b-0">
      <div className="flex flex-col gap-1">
        <span className="font-medium">{requested}</span>
        <span className="text-sm text-ink-secondary">
          {t(STATUS[e.status])}
          {e.status === 'ready' && e.expires_at
            ? ` · ${t('admin.export.until', { date: date(e.expires_at, { dateStyle: 'medium' }) })}`
            : ''}
        </span>
        {e.status === 'ready' || e.status === 'expired' ? (
          <span className="ns-tabular text-sm text-ink-secondary">
            {t('admin.export.records', { count: e.counts.rows ?? 0 })}
            {' · '}
            {t('admin.export.files', { count: e.counts.files ?? 0 })}
            {e.size_bytes
              ? ` · ${number(e.size_bytes / 1024 ** 2, { style: 'unit', unit: 'megabyte', maximumFractionDigits: 1 })}`
              : ''}
          </span>
        ) : null}
      </div>
      {e.status === 'ready' ? (
        <Button
          compact
          busy={busy}
          onClick={() => void download()}
          aria-label={t('admin.export.downloadLabel', { date: requested })}
        >
          {t('admin.export.download')}
        </Button>
      ) : null}
    </li>
  );
}

function ExportSection() {
  const { t } = useI18n();
  const stepUp = useStepUp();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const list = $api.useQuery('get', '/api/v1/organization/exports', undefined, {
    refetchInterval: (query) =>
      query.state.data?.some((e) => e.status === 'queued' || e.status === 'running') ? 3000 : false,
  });
  const building = list.data?.some((e) => e.status === 'queued' || e.status === 'running') ?? false;
  const prepare = async () => {
    setBusy(true);
    setFailure(null);
    try {
      await stepUp(() => api.POST('/api/v1/organization/export'));
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/organization/exports'] });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <section aria-labelledby="admin-export" className="flex max-w-3xl flex-col gap-4">
      <h2 id="admin-export" className="text-heading-sm font-semibold">
        {t('admin.export')}
      </h2>
      <p className="max-w-prose text-ink-secondary">{t('admin.export.help')}</p>
      <div>
        <Button variant="primary" busy={busy} disabled={building} onClick={() => void prepare()}>
          {t('admin.export.prepare')}
        </Button>
      </div>
      <div aria-live="polite">
        {building ? <p role="status">{t('admin.export.preparing')}</p> : null}
        {failure ? <p className="text-danger">{failure}</p> : null}
      </div>
      {list.data ? (
        list.data.length ? (
          <div className="flex flex-col gap-1">
            <h3 className="font-medium">{t('admin.export.recent')}</h3>
            <ul>
              {list.data.map((e) => (
                <ExportRow key={e.id} e={e} onFailure={setFailure} />
              ))}
            </ul>
          </div>
        ) : (
          <p className="text-ink-secondary">{t('admin.export.none')}</p>
        )
      ) : list.isError ? (
        <ErrorState message={t('state.error.title')} onRetry={() => void list.refetch()} />
      ) : (
        <LoadingState label={t('admin.export')} />
      )}
    </section>
  );
}

const SUPPORT = 'iam.privileged_grants:manage';
const ACCESS_STATUS = {
  requested: 'admin.support.status.requested',
  declined: 'admin.support.status.declined',
  revoked: 'admin.support.status.revoked',
  ended: 'admin.support.status.ended',
} as const;

function Reads({ id }: { id: string }) {
  const { t, date } = useI18n();
  const reads = $api.useQuery('get', '/api/v1/support-access-requests/{access_id}/reads', {
    params: { path: { access_id: id } },
  });
  if (!reads.data) return reads.isError ? <p className="text-danger">{t('state.error.title')}</p> : null;
  return (
    <ul className="flex flex-col gap-1 text-sm">
      {reads.data.map((r, i) => (
        <li key={i} className="flex flex-wrap gap-x-3">
          <span className="ns-tabular text-ink-secondary">
            {date(r.at, { dateStyle: 'short', timeStyle: 'medium' })}
          </span>
          <code dir="ltr" className="break-all">
            {r.path}
          </code>
        </li>
      ))}
    </ul>
  );
}

function AccessRow({ a, onFailure }: { a: Access; onFailure: (message: string) => void }) {
  const { t, date } = useI18n();
  const stepUp = useStepUp();
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [showReads, setShowReads] = useState(false);
  const act = async (action: 'approve' | 'revoke') => {
    setBusy(true);
    try {
      const path = { params: { path: { access_id: a.id } } };
      if (action === 'approve')
        await stepUp(() => api.POST('/api/v1/support-access-requests/{access_id}/approve', path));
      else await api.POST('/api/v1/support-access-requests/{access_id}/revoke', path);
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/support-access-requests'] });
    } catch (error) {
      onFailure(problemMessage(error, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  const state =
    a.status === 'active' && a.ends_at
      ? t('admin.support.status.active', { date: date(a.ends_at, { dateStyle: 'medium', timeStyle: 'short' }) })
      : t(ACCESS_STATUS[a.status === 'active' ? 'ended' : a.status]);
  return (
    <li className="flex flex-col gap-2 border-b border-line py-3 last:border-b-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <span className="font-medium">
            {a.operator_name} <span className="font-normal text-ink-secondary">({a.operator_email})</span>
          </span>
          <span className="text-sm">{t('admin.support.reason', { reason: a.reason })}</span>
          <span className="text-sm text-ink-secondary">
            {date(a.requested_at, { dateStyle: 'medium' })}
            {' · '}
            {t('admin.support.hours', { count: a.hours })}
            {' · '}
            {state}
          </span>
          {a.status !== 'requested' && a.status !== 'declined' ? (
            <span className="text-sm text-ink-secondary">{t('admin.support.reads', { count: a.reads })}</span>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-2">
          {a.status === 'requested' ? (
            <>
              <Button
                compact
                variant="primary"
                busy={busy}
                onClick={() => void act('approve')}
                aria-label={t('admin.support.approveLabel', { name: a.operator_name })}
              >
                {t('admin.support.approve')}
              </Button>
              <Button
                compact
                disabled={busy}
                onClick={() => void act('revoke')}
                aria-label={t('admin.support.declineLabel', { name: a.operator_name })}
              >
                {t('admin.support.decline')}
              </Button>
            </>
          ) : null}
          {a.status === 'active' ? (
            <Button
              compact
              busy={busy}
              onClick={() => void act('revoke')}
              aria-label={t('admin.support.revokeLabel', { name: a.operator_name })}
            >
              {t('admin.support.revoke')}
            </Button>
          ) : null}
          {a.reads > 0 ? (
            <Button compact variant="ghost" aria-expanded={showReads} onClick={() => setShowReads(!showReads)}>
              {t(showReads ? 'admin.support.hideReads' : 'admin.support.showReads')}
            </Button>
          ) : null}
        </div>
      </div>
      {showReads ? <Reads id={a.id} /> : null}
    </li>
  );
}

function SupportSection() {
  const { t } = useI18n();
  const [failure, setFailure] = useState<string | null>(null);
  const list = $api.useQuery('get', '/api/v1/support-access-requests');
  return (
    <section aria-labelledby="admin-support" className="flex max-w-3xl flex-col gap-4">
      <h2 id="admin-support" className="text-heading-sm font-semibold">
        {t('admin.support')}
      </h2>
      <p className="max-w-prose text-ink-secondary">{t('admin.support.help')}</p>
      <div aria-live="polite">{failure ? <p className="text-danger">{failure}</p> : null}</div>
      {list.data ? (
        list.data.length ? (
          <ul>
            {list.data.map((a) => (
              <AccessRow key={a.id} a={a} onFailure={setFailure} />
            ))}
          </ul>
        ) : (
          <p className="text-ink-secondary">{t('admin.support.none')}</p>
        )
      ) : list.isError ? (
        <ErrorState message={t('state.error.title')} onRetry={() => void list.refetch()} />
      ) : (
        <LoadingState label={t('admin.support')} />
      )}
    </section>
  );
}

export function AdminSettingsPage() {
  const { t } = useI18n();
  const { can } = useAuth();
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
      {can(EXPORT) ? <ExportSection /> : null}
      {can(SUPPORT) ? <SupportSection /> : null}
    </div>
  );
}
