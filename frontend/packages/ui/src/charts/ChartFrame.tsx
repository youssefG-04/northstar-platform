import { useI18n } from '@northstar/i18n';
import { useEffect, useRef, useState, type ReactNode } from 'react';

import { Button } from '../components/Button';

export interface TableColumn {
  key: string;
  header: string;
  numeric?: boolean;
}

/**
 * Shared chart chrome (DESIGN_SYSTEM §8; FRONTEND_COMPONENT_SPECIFICATION §2.16): title, legend (>= 2 series),
 * the always-present "View as table" toggle, container-aware width, and the tooltip layer.
 */
export function ChartFrame({
  title,
  legend,
  cue,
  table,
  children,
}: {
  title: string;
  legend?: { id: string; label: string; color: string }[];
  cue?: string | undefined;
  table: { columns: TableColumn[]; rows: Record<string, ReactNode>[] };
  children: (width: number) => ReactNode;
}) {
  const { t } = useI18n();
  const [asTable, setAsTable] = useState(false);
  const [width, setWidth] = useState(640);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const element = box.current;
    if (!element || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width > 0) setWidth(Math.floor(entry.contentRect.width));
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return (
    <figure className="m-0 flex flex-col gap-3 rounded-lg border border-line bg-surface p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <figcaption className="text-heading-sm font-semibold text-ink">{title}</figcaption>
        <Button compact aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
          {asTable ? t('chart.viewChart') : t('chart.viewTable')}
        </Button>
      </div>
      {legend && legend.length >= 2 && !asTable ? (
        <ul
          className="m-0 flex list-none flex-wrap gap-4 p-0 text-sm text-ink-secondary"
          aria-label={t('chart.legend')}
        >
          {legend.map((item) => (
            <li key={item.id} className="flex items-center gap-2">
              <span
                aria-hidden="true"
                className="inline-block h-0.5 w-4 rounded-sm"
                style={{ background: item.color }}
              />
              {item.label}
            </li>
          ))}
        </ul>
      ) : null}
      {cue && !asTable ? <p className="m-0 text-sm text-ink-muted">{cue}</p> : null}
      <div ref={box} className="relative min-w-0">
        {asTable ? (
          <table className="w-full border-collapse text-md">
            <caption className="sr-only">{title}</caption>
            <thead className="bg-subtle">
              <tr>
                {table.columns.map((c) => (
                  <th
                    key={c.key}
                    scope="col"
                    className={`h-9 px-3 text-sm font-semibold text-ink-secondary ${c.numeric ? 'text-end' : 'text-start'}`}
                  >
                    {c.header}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {table.rows.map((row, i) => (
                <tr key={i} className="border-t border-line">
                  {table.columns.map((c) => (
                    <td key={c.key} className={`h-9 px-3 text-ink ${c.numeric ? 'ns-tabular text-end' : 'text-start'}`}>
                      {row[c.key]}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          children(width)
        )}
      </div>
    </figure>
  );
}

export function Tooltip({ x, y, children }: { x: number; y: number; children: ReactNode }) {
  return (
    <div
      aria-hidden="true"
      className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border border-line bg-raised px-3 py-2 text-sm text-ink shadow-2"
      style={{ left: x, top: y - 8 }}
    >
      {children}
    </div>
  );
}
