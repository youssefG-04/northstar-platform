/**
 * DataGrid (FRONTEND_COMPONENT_SPECIFICATION §2.5) on TanStack Table v9. The server pages, sorts and filters; the grid
 * renders one page of rows plus "Load more" (cursor pagination, never unbounded). Keyboard: arrow keys move between
 * cells (mirrored in RTL), Home/End jump within a row. Numeric columns align at the logical end. Every state of
 * DESIGN_SYSTEM §13 is built in. Cells never wrap: narrow containers scroll the grid sideways, not the page.
 */
import { useI18n } from '@northstar/i18n';
import { createColumnHelper, tableFeatures, useTable, type RowData } from '@tanstack/react-table';
import { useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';

import { cn } from '../cn';
import { Button } from './Button';
import { ErrorState, LoadingState, NoPermissionState } from './States';

export interface GridColumn<T extends RowData> {
  id: string;
  header: string;
  cell: (row: T) => ReactNode;
  align?: 'start' | 'end';
}

export interface DataGridProps<T extends RowData> {
  label: string;
  columns: GridColumn<T>[];
  rows: T[] | undefined;
  getRowId: (row: T) => string;
  status: 'loading' | 'ready' | 'error' | 'forbidden';
  error?: { message?: string | undefined; requestId?: string | undefined };
  onRetry?: (() => void) | undefined;
  forbiddenWho?: string;
  empty: ReactNode;
  hasMore?: boolean;
  loadingMore?: boolean;
  onLoadMore?: () => void;
  density?: 'comfortable' | 'compact';
}

const features = tableFeatures({});
const NO_ROWS: never[] = [];

export function DataGrid<T extends RowData>(props: DataGridProps<T>) {
  const { t, dir } = useI18n();
  const helper = useMemo(() => createColumnHelper<typeof features, T>(), []);
  const columns = useMemo(
    () =>
      helper.columns(
        props.columns.map((c) =>
          helper.display({ id: c.id, header: c.header, cell: ({ row }) => c.cell(row.original) }),
        ),
      ),
    [helper, props.columns],
  );
  const table = useTable({
    features,
    columns,
    data: (props.rows ?? NO_ROWS) as T[],
    getRowId: (row: T) => props.getRowId(row),
  });
  const [focus, setFocus] = useState<[number, number]>([0, 0]);
  const tableRef = useRef<HTMLTableElement>(null);

  if (props.status === 'loading') return <LoadingState label={props.label} />;
  if (props.status === 'forbidden') return <NoPermissionState whoCanGrant={props.forbiddenWho ?? ''} />;
  if (props.status === 'error') {
    return <ErrorState message={props.error?.message} requestId={props.error?.requestId} onRetry={props.onRetry} />;
  }
  const rows = table.getRowModel().rows;
  if (!rows.length) return <>{props.empty}</>;

  const columnCount = props.columns.length;
  const move = (event: KeyboardEvent<HTMLTableElement>) => {
    const [r, c] = focus;
    const forward = dir === 'rtl' ? 'ArrowLeft' : 'ArrowRight';
    const backward = dir === 'rtl' ? 'ArrowRight' : 'ArrowLeft';
    const next: Record<string, [number, number]> = {
      ArrowDown: [Math.min(r + 1, rows.length), c],
      ArrowUp: [Math.max(r - 1, 0), c],
      [forward]: [r, Math.min(c + 1, columnCount - 1)],
      [backward]: [r, Math.max(c - 1, 0)],
      Home: [r, 0],
      End: [r, columnCount - 1],
    };
    const target = next[event.key];
    if (!target) return;
    event.preventDefault();
    setFocus(target);
    tableRef.current?.querySelector<HTMLElement>(`[data-cell="${target[0]}:${target[1]}"]`)?.focus();
  };
  const rowHeight = props.density === 'compact' ? 'h-9' : 'h-11';

  return (
    <div className="flex flex-col gap-3 @container">
      <div className="overflow-x-auto rounded-md border border-line bg-surface">
        <table
          ref={tableRef}
          role="grid"
          aria-label={props.label}
          aria-rowcount={rows.length + 1}
          onKeyDown={move}
          className="w-full border-collapse text-md"
        >
          <thead className="bg-subtle">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id} aria-rowindex={1}>
                {group.headers.map((header, c) => (
                  <th
                    key={header.id}
                    scope="col"
                    data-cell={`0:${c}`}
                    tabIndex={focus[0] === 0 && focus[1] === c ? 0 : -1}
                    className={cn(
                      'h-10 whitespace-nowrap px-4 text-sm font-semibold text-ink-secondary',
                      props.columns[c]?.align === 'end' ? 'text-end' : 'text-start',
                    )}
                  >
                    {props.columns[c]?.header}
                  </th>
                ))}
              </tr>
            ))}
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={row.id} aria-rowindex={r + 2} className={cn('border-t border-line hover:bg-hover', rowHeight)}>
                {row.getAllCells().map((cell, c) => (
                  <td
                    key={cell.id}
                    data-cell={`${r + 1}:${c}`}
                    tabIndex={focus[0] === r + 1 && focus[1] === c ? 0 : -1}
                    className={cn(
                      'whitespace-nowrap px-4 text-ink',
                      props.columns[c]?.align === 'end' ? 'ns-tabular text-end' : 'text-start',
                    )}
                  >
                    <table.FlexRender cell={cell} />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="flex items-center justify-between gap-3 text-sm text-ink-muted">
        <span aria-live="polite">{t('grid.rows', { count: rows.length })}</span>
        {props.hasMore ? (
          <Button compact busy={props.loadingMore ?? false} onClick={props.onLoadMore}>
            {t('grid.loadMore')}
          </Button>
        ) : null}
      </div>
    </div>
  );
}
