/** One thing for the client to decide, as a row of a list. */
import { Icon } from '@northstar/ui';
import { Link } from '@tanstack/react-router';

import { useT } from './i18n';
import { ItemStatus, kindLabel, type Item } from './shared';

export function ItemRow({ item }: { item: Item }) {
  const { t, date, money } = useT();
  const due = item.due_on
    ? t(item.kind === 'deliverable' ? 'item.due' : 'item.validUntil', { date: date(item.due_on) })
    : '';
  return (
    <li>
      <Link
        to="/approvals/$kind/$id"
        params={{ kind: item.kind, id: item.id }}
        className="flex items-center justify-between gap-3 rounded-lg border border-line bg-surface p-4 hover:bg-hover"
      >
        <span className="flex min-w-0 flex-col gap-1">
          <span className="truncate font-semibold text-ink">
            <bdi>{item.title}</bdi>
          </span>
          <span className="text-sm text-ink-secondary">
            {kindLabel(t, item.kind)}
            {item.number ? (
              <>
                {' · '}
                <bdi>{item.number}</bdi>
              </>
            ) : null}
            {item.total_minor !== null ? (
              <span className="ns-tabular"> · {money(item.total_minor, item.currency)}</span>
            ) : null}
            {due ? ` · ${due}` : ''}
          </span>
        </span>
        <span className="flex shrink-0 items-center gap-2">
          {item.status !== 'open' ? <ItemStatus status={item.status} /> : null}
          <Icon name="chevronNext" />
        </span>
      </Link>
    </li>
  );
}
