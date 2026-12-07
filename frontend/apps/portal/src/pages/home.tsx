/** P-01: what waits for the client, and what they owe. */
import { ErrorState, Icon, LoadingState } from '@northstar/ui';
import { Link } from '@tanstack/react-router';

import { useT } from '../i18n';
import { ItemRow } from '../item';
import { useHome } from '../shared';

export function HomePage() {
  const { t, money } = useT();
  const home = useHome();
  if (home.isPending) return <LoadingState />;
  if (!home.data) return <ErrorState message={t('error.title')} onRetry={() => void home.refetch()} />;
  const { waiting, owed } = home.data;
  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="waiting">
        <h1 id="waiting" className="mb-3 text-heading-md font-semibold text-ink">
          {t('home.waiting', { count: waiting.length })}
        </h1>
        {waiting.length ? (
          <ul className="flex flex-col gap-2">
            {waiting.map((item) => (
              <ItemRow key={`${item.kind}-${item.id}`} item={item} />
            ))}
          </ul>
        ) : (
          <p className="flex items-center gap-2 rounded-lg border border-line bg-surface p-4 text-ink-secondary">
            <Icon name="checkCircle" /> {t('home.nothingWaiting')}
          </p>
        )}
      </section>
      {owed.length ? (
        <section aria-labelledby="money" className="rounded-lg border border-line bg-surface p-4">
          <h2 id="money" className="mb-2 text-heading-sm font-semibold text-ink">
            {t('home.invoices')}
          </h2>
          <dl className="flex flex-col gap-2">
            {owed.map((o) => (
              <div key={o.currency} className="flex flex-wrap items-baseline justify-between gap-2">
                <dt className="text-ink-secondary">{t('home.owed')}</dt>
                <dd className="ns-tabular font-semibold text-ink">
                  {money(o.owed_minor, o.currency)}
                  {o.overdue_minor ? (
                    <span className="ms-2 text-sm font-normal text-danger">
                      {t('home.overdue', { amount: money(o.overdue_minor, o.currency) })}
                    </span>
                  ) : null}
                </dd>
              </div>
            ))}
          </dl>
          <Link to="/invoices" className="mt-3 inline-block text-brand-text underline">
            {t('home.seeInvoices')}
          </Link>
        </section>
      ) : null}
    </div>
  );
}
