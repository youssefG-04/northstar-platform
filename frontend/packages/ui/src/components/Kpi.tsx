/**
 * KpiTile and AllowanceMeter (FRONTEND_COMPONENT_SPECIFICATION §2.14, §2.15).
 *
 * A tile never shows zero for missing data: it says the figure is unavailable and why (L-15, N-17). A meter's
 * thresholds (80% warning, 100% danger) carry an icon and words, never colour alone; it fills from the inline start,
 * so from the right in Arabic.
 */
import type { ReactNode } from 'react';

import { cn } from '../cn';
import { Icon } from './icons';

export type KpiState =
  | { kind: 'value'; value: string; full?: string }
  | { kind: 'unavailable'; reason: string }
  | { kind: 'restricted'; reason: string };

export interface KpiTileProps {
  label: string;
  state: KpiState;
  /** e.g. "↑ 12% vs last month": text, so the change is never colour alone */
  delta?: { text: string; tone: 'good' | 'bad' | 'neutral' } | undefined;
  /** a link to the records behind the figure */
  action?: ReactNode | undefined;
}

export function KpiTile({ label, state, delta, action }: KpiTileProps) {
  return (
    <section aria-label={label} className="flex min-w-0 flex-col gap-1 rounded-lg border border-line bg-surface p-4">
      <h3 className="text-sm font-medium text-ink-secondary">{label}</h3>
      {state.kind === 'value' ? (
        <p className="ns-tabular truncate text-heading-lg font-semibold text-ink" title={state.full ?? state.value}>
          {state.value}
        </p>
      ) : (
        <p className="flex items-start gap-1 text-sm text-ink-secondary">
          <Icon name={state.kind === 'restricted' ? 'lock' : 'info'} size={16} className="mt-0.5 shrink-0" />
          <span>{state.reason}</span>
        </p>
      )}
      {delta && state.kind === 'value' ? (
        <p
          className={cn(
            'text-sm',
            delta.tone === 'good' ? 'text-success' : delta.tone === 'bad' ? 'text-danger' : 'text-ink-secondary',
          )}
        >
          {delta.text}
        </p>
      ) : null}
      {action ? <div className="mt-auto pt-1 text-sm">{action}</div> : null}
    </section>
  );
}

export interface AllowanceMeterProps {
  label: string;
  /** what is used and what is available, in the same unit */
  used: number;
  total: number;
  /** "34 of 40 h · 85%" */
  summary: string;
  /** words for the thresholds, e.g. { warning: 'Nearly used', danger: 'Used up' } */
  states: { warning: string; danger: string };
  /** "+6 h over", shown when used is above total */
  over?: string | undefined;
}

export function AllowanceMeter({ label, used, total, summary, states, over }: AllowanceMeterProps) {
  const percent = total > 0 ? (used / total) * 100 : 0;
  const level = percent >= 100 ? 'danger' : percent >= 80 ? 'warning' : 'normal';
  const filled = Math.min(percent, 100);
  const beyond = total > 0 && used > total ? Math.min(((used - total) / used) * 100, 100) : 0;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
        <span className="font-medium text-ink">{label}</span>
        <span className="ns-tabular text-ink-secondary">{summary}</span>
      </div>
      <div
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(Math.min(percent, 100))}
        aria-valuetext={summary}
        className="flex h-2 w-full overflow-hidden rounded-full bg-subtle"
      >
        <div
          className={cn(
            'h-full',
            level === 'danger' ? 'bg-danger-solid' : level === 'warning' ? 'bg-warning' : 'bg-brand',
          )}
          style={{ width: `${beyond ? 100 - beyond : filled}%` }}
        />
        {beyond ? (
          <div
            className="h-full text-danger"
            style={{
              width: `${beyond}%`,
              backgroundImage: 'repeating-linear-gradient(45deg, currentColor 0 3px, transparent 3px 6px)',
            }}
          />
        ) : null}
      </div>
      {level !== 'normal' ? (
        <p className={cn('flex items-center gap-1 text-sm', level === 'danger' ? 'text-danger' : 'text-warning')}>
          <Icon name={level === 'danger' ? 'xOctagon' : 'alert'} size={14} />
          {level === 'danger' ? states.danger : states.warning}
          {over ? <span className="ns-tabular">· {over}</span> : null}
        </p>
      ) : null}
    </div>
  );
}
