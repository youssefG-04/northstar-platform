/** Shared pieces of the delivery pages (S1.5a): statuses, the staffing list and small helpers. */
import { $api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { ErrorState, LoadingState, NoPermissionState, StatusBadge, type Tone } from '@northstar/ui';
import type { ReactNode } from 'react';

import { problemMessage } from '../../app/forms';

export type Project = Schemas['ProjectOut'];
export type ProjectRow = Schemas['ProjectRowOut'];
export type Task = Schemas['TaskOut'];
export type Deliverable = Schemas['DeliverableOut'];
export type DeliverableType = Schemas['DeliverableTypeOut'];
export type Campaign = Schemas['CampaignOut'];
export type Staff = Schemas['StaffOut'];

export const TASK_STATUSES = ['backlog', 'to_do', 'in_progress', 'in_review', 'done', 'cancelled'] as const;
export const PRIORITIES = ['low', 'medium', 'high', 'urgent'] as const;

/** The moves a person may make by hand; "done" only comes from the quality approval (D-5). */
export const NEXT: Record<string, readonly string[]> = {
  backlog: ['to_do', 'cancelled'],
  to_do: ['in_progress', 'backlog', 'cancelled'],
  in_progress: ['in_review', 'to_do', 'cancelled'],
  in_review: ['in_progress'],
  done: ['in_progress'],
  cancelled: ['to_do'],
};

const TASK_TONE: Record<string, Tone> = {
  backlog: 'neutral',
  to_do: 'info',
  in_progress: 'info',
  in_review: 'warning',
  done: 'success',
  cancelled: 'neutral',
};
const PROJECT_TONE: Record<string, Tone> = {
  planning: 'neutral',
  active: 'info',
  on_hold: 'warning',
  closed: 'success',
  cancelled: 'neutral',
};
const DELIVERABLE_TONE: Record<string, Tone> = {
  draft: 'neutral',
  in_review: 'warning',
  changes_requested: 'danger',
  approved: 'success',
};
const CAMPAIGN_TONE: Record<string, Tone> = { planned: 'neutral', active: 'info', paused: 'warning', ended: 'success' };

export function TaskStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return <StatusBadge tone={TASK_TONE[status] ?? 'neutral'} label={t(`task.status.${status}` as MessageKey)} />;
}

export function ProjectStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return <StatusBadge tone={PROJECT_TONE[status] ?? 'neutral'} label={t(`project.status.${status}` as MessageKey)} />;
}

export function DeliverableStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return (
    <StatusBadge tone={DELIVERABLE_TONE[status] ?? 'neutral'} label={t(`deliverable.status.${status}` as MessageKey)} />
  );
}

export function CampaignStatus({ status }: { status: string }) {
  const { t } = useI18n();
  return <StatusBadge tone={CAMPAIGN_TONE[status] ?? 'neutral'} label={t(`campaign.status.${status}` as MessageKey)} />;
}

/** People one may staff (empty when one may not staff anyone). */
export function useStaff(): Staff[] {
  const { can } = useAuth();
  const allowed = can('delivery.projects:manage') || can('delivery.tasks:assign');
  const query = $api.useQuery('get', '/api/v1/delivery/people', {}, { enabled: allowed });
  return query.data ?? [];
}

export function useMe(): string {
  const { state } = useAuth();
  return state.status === 'signed-in' ? (state.me.membership?.id ?? '') : '';
}

export function clientName(row: { company_name_en: string; company_name_ar: string }, locale: string): string {
  return locale === 'ar' ? row.company_name_ar || row.company_name_en : row.company_name_en || row.company_name_ar;
}

export function hours(minutes: number, f: ReturnType<typeof useI18n>): string {
  return f.t('delivery.hours', { hours: f.number(minutes / 60, { maximumFractionDigits: 1 }) });
}

export function ifMatch(version: number): { 'If-Match': string } {
  return { 'If-Match': `"${version}"` };
}

/** Loading, no-permission and error states for a record page; `children` renders once loaded. */
export function RecordState({
  query,
  children,
}: {
  query: { isPending: boolean; error: unknown };
  children: ReactNode;
}) {
  const { t } = useI18n();
  if (query.isPending) return <LoadingState />;
  if (query.error instanceof ProblemError && query.error.status === 403)
    return <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />;
  if (query.error)
    return (
      <ErrorState message={problemMessage(query.error, t('state.error.title'))} onRetry={() => location.reload()} />
    );
  return <>{children}</>;
}
