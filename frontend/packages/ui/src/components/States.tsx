/**
 * The five standard states every data surface implements (DESIGN_SYSTEM §13): loading, empty, error, no permission,
 * plan limit. They never show partial or sample data.
 */
import { useI18n } from '@northstar/i18n';
import { useEffect, useState, type ReactNode } from 'react';

import { Button } from './Button';
import { Icon, type IconName } from './icons';

function useDelayed(ms: number): boolean {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setVisible(true), ms);
    return () => clearTimeout(timer);
  }, [ms]);
  return visible;
}

/** Skeleton rows that appear after 100 ms, in the final layout's shape (no layout shift). */
export function LoadingState({ rows = 5, label }: { rows?: number; label?: string }) {
  const { t } = useI18n();
  const visible = useDelayed(100);
  return (
    <div role="status" aria-live="polite" aria-label={label ?? t('state.loading')} className="flex flex-col gap-2 p-4">
      {visible
        ? Array.from({ length: rows }, (_, i) => <div key={i} className="h-5 animate-pulse rounded-sm bg-subtle" />)
        : null}
    </div>
  );
}

function Panel({
  icon,
  title,
  children,
  action,
}: {
  icon: IconName;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-12 text-center">
      <Icon name={icon} size={24} className="text-ink-muted" />
      <h2 className="text-heading-sm font-semibold text-ink">{title}</h2>
      {children ? <div className="max-w-prose text-md text-ink-secondary">{children}</div> : null}
      {action}
    </div>
  );
}

/** "No data yet" (purpose + first action) or "no results for these filters" (with Clear filters). */
export function EmptyState(
  props:
    | { variant?: 'no-data'; title: string; body: ReactNode; action?: ReactNode }
    | { variant: 'no-results'; onClearFilters: () => void },
) {
  const { t } = useI18n();
  if (props.variant === 'no-results') {
    return (
      <Panel
        icon="circleDashed"
        title={t('state.empty.noResults.title')}
        action={<Button onClick={props.onClearFilters}>{t('state.empty.clearFilters')}</Button>}
      />
    );
  }
  return (
    <Panel icon="circleDashed" title={props.title} action={props.action}>
      {props.body}
    </Panel>
  );
}

/** What failed, a retry, and the request ID to quote to support (copyable). */
export function ErrorState({
  message,
  requestId,
  onRetry,
}: {
  message?: string | undefined;
  requestId?: string | undefined;
  onRetry?: (() => void) | undefined;
}) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  return (
    <div role="alert">
      <Panel
        icon="xOctagon"
        title={t('state.error.title')}
        action={
          <div className="flex flex-wrap items-center justify-center gap-2">
            {onRetry ? (
              <Button variant="primary" onClick={onRetry}>
                <Icon name="refresh" />
                {t('state.error.retry')}
              </Button>
            ) : null}
            {requestId ? (
              <Button
                onClick={() => {
                  void navigator.clipboard?.writeText(requestId);
                  setCopied(true);
                }}
              >
                <Icon name="copy" />
                {copied ? t('state.error.copied') : t('state.error.copy')}
              </Button>
            ) : null}
          </div>
        }
      >
        {message ? <p>{message}</p> : null}
        {requestId ? (
          <p className="mt-1 text-sm text-ink-muted">
            {t('state.error.requestId')}: <bdi className="ns-tabular">{requestId}</bdi>
          </p>
        ) : null}
      </Panel>
    </div>
  );
}

/** No data leaks through counts or titles; says who can grant access. */
export function NoPermissionState({ whoCanGrant }: { whoCanGrant: string }) {
  const { t } = useI18n();
  return (
    <Panel icon="shield" title={t('state.noPermission.title')}>
      {whoCanGrant}
    </Panel>
  );
}

export function PlanLimitState({ action }: { action?: ReactNode }) {
  const { t } = useI18n();
  return (
    <Panel icon="info" title={t('state.planLimit.title')} action={action}>
      {t('state.planLimit.body')}
    </Panel>
  );
}
