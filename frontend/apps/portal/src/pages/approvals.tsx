/** Everything the agency sent for a decision: what waits, and what was decided. */
import { $api } from '@northstar/api-client';
import { EmptyState, ErrorState, LoadingState } from '@northstar/ui';
import { Link, useSearch } from '@tanstack/react-router';

import { useT } from '../i18n';
import { ItemRow } from '../item';

export function ApprovalsPage() {
  const { t } = useT();
  const { decided } = useSearch({ from: '/portal/approvals' });
  const query = $api.useQuery('get', '/api/v1/portal/approvals', { params: { query: { waiting: !decided } } });
  const tabs = [
    { label: t('approvals.waiting'), search: { decided: undefined }, active: !decided },
    { label: t('approvals.decided'), search: { decided: true }, active: Boolean(decided) },
  ];
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-heading-md font-semibold text-ink">{t('nav.approvals')}</h1>
      <div role="tablist" aria-label={t('nav.approvals')} className="flex gap-2">
        {tabs.map((tab) => (
          <Link
            key={tab.label}
            to="/approvals"
            search={tab.search}
            role="tab"
            aria-selected={tab.active}
            className={`rounded-full border px-3 py-1 ${tab.active ? 'border-brand bg-brand-subtle font-semibold text-ink' : 'border-line text-ink-secondary'}`}
          >
            {tab.label}
          </Link>
        ))}
      </div>
      {query.isPending ? (
        <LoadingState />
      ) : query.isError ? (
        <ErrorState message={t('error.title')} onRetry={() => void query.refetch()} />
      ) : query.data.length ? (
        <ul className="flex flex-col gap-2">
          {query.data.map((item) => (
            <ItemRow key={`${item.kind}-${item.id}`} item={item} />
          ))}
        </ul>
      ) : (
        <EmptyState
          title={t(decided ? 'approvals.noneDecided' : 'approvals.noneWaiting')}
          body={t('approvals.emptyBody')}
        />
      )}
    </div>
  );
}
