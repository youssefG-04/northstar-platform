/**
 * Timeline / Gantt (FRONTEND_COMPONENT_SPECIFICATION §2.8; built, not bought: ADR-0026).
 *
 * - Rows are phases, tasks and milestones; bars run from start to end, both days included; dependency arrows;
 *   milestones are diamonds; a today line. Zoom: week, month, quarter.
 * - A grid of names and dates sits at the logical start. It has one tab stop: arrows move between rows and
 *   columns (mirrored in RTL), Enter follows a name's link or opens the dates. The drawing is hidden from screen
 *   readers; everything it shows is in the grid as text.
 * - Editing: drag a bar or either end. Every drag has a single-pointer and keyboard alternative, the dates dialog
 *   (WCAG 2.5.7). Dependency violations are flagged in words and in red, never fixed (D-4).
 * - RTL: time runs right to left and arrows mirror (UX_RESEARCH §3; U3 pending).
 */
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from 'react';

import { cn } from '../cn';
import { Button } from '../components/Button';
import { Dialog } from '../components/Dialog';
import { TextField } from '../components/Field';
import { Icon } from '../components/icons';
import {
  arrowPath,
  centreOf,
  dragDays,
  moved,
  PX_PER_DAY,
  rangeOf,
  span,
  ticks,
  violations,
  ZOOMS,
  type DragMode,
  type Zoom,
} from './geometry';

export interface GanttItem {
  id: string;
  kind: 'phase' | 'task' | 'milestone';
  title: string;
  start?: string | null | undefined; // tasks and phases; a milestone has only `end`
  end?: string | null | undefined;
  done?: boolean | undefined;
  muted?: boolean | undefined; // cancelled: drawn quietly
  dependsOn?: readonly string[] | undefined;
  editable?: boolean | undefined;
  detail?: string | undefined; // a second line under the name, e.g. who does it
}

export interface GanttProps {
  label: string;
  items: readonly GanttItem[];
  today: string;
  zoom: Zoom;
  onZoomChange: (zoom: Zoom) => void;
  /** The name of a row; links must take `tabIndex={-1}` (the grid owns focus). Defaults to plain text. */
  renderTitle?: (item: GanttItem) => ReactNode;
  /** Save new dates (a drag or the dialog). Reject with an Error whose message is shown to the person. */
  onReschedule: (item: GanttItem, start: string, end: string) => Promise<void>;
}

const ROW = 52;
const HEADER = 48;
const BAR = 18;

interface Drag {
  id: string;
  mode: DragMode;
  x0: number;
  days: number;
}

function datesOf(item: GanttItem): { start: string; end: string } | null {
  const end = item.end ?? item.start;
  const start = item.kind === 'milestone' ? end : (item.start ?? item.end);
  return start && end ? { start, end } : null;
}

export function Gantt({ label, items, today, zoom, onZoomChange, renderTitle, onReschedule }: GanttProps) {
  const f = useI18n();
  const { t, dir } = f;
  const gridId = useId();
  const px = PX_PER_DAY[zoom];
  const [drag, setDrag] = useState<Drag | null>(null);
  const [pending, setPending] = useState<Record<string, { start: string; end: string }>>({});
  const [editing, setEditing] = useState<GanttItem | null>(null);
  const [announcement, setAnnouncement] = useState('');
  const [active, setActive] = useState({ row: 0, col: 0 });
  const [focused, setFocused] = useState(false); // the row highlight shows while the grid has focus
  const cells = useRef(new Map<string, HTMLDivElement | null>());
  const scroller = useRef<HTMLDivElement>(null);

  const shown = useMemo(() => items.map((i) => (pending[i.id] ? { ...i, ...pending[i.id] } : i)), [items, pending]);
  const dated = shown.map((i) => ({ item: i, dates: datesOf(i) }));
  const range = rangeOf(
    dated.flatMap((d) => (d.dates ? [d.dates.start, d.dates.end] : [])),
    today,
  );
  const { first, days } = range;
  const conflicts = useMemo(
    () => violations(shown.filter((i) => i.kind === 'task').map((i) => ({ ...i, ...datesOf(i) }))),
    [shown],
  );
  const width = range.days * px;
  const height = HEADER + shown.length * ROW;
  const titles = new Map(shown.map((i) => [i.id, i.title]));
  const list = useList();
  const day = (iso: string, options: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short' }) =>
    f.date(`${iso}T00:00:00Z`, { ...options, timeZone: 'UTC' });
  const datesText = (d: { start: string; end: string } | null, kind: GanttItem['kind']) =>
    !d
      ? t('gantt.noDates')
      : kind === 'milestone' || d.start === d.end
        ? day(d.end)
        : `${day(d.start)} – ${day(d.end)}`;

  // Keep today in view when the zoom or the span changes (a third of the way in, along time).
  useLayoutEffect(() => {
    const box = scroller.current;
    if (!box) return;
    const x = centreOf(today, { first, days }, px, dir);
    box.scrollLeft = dir === 'rtl' ? x - (box.clientWidth * 2) / 3 : x - box.clientWidth / 3;
  }, [today, first, days, px, dir]);

  const save = async (item: GanttItem, start: string, end: string) => {
    setPending((p) => ({ ...p, [item.id]: { start, end } }));
    try {
      await onReschedule(item, start, end);
      setAnnouncement(t('gantt.announce.moved', { title: item.title, dates: datesText({ start, end }, item.kind) }));
    } finally {
      setPending((p) => Object.fromEntries(Object.entries(p).filter(([id]) => id !== item.id)));
    }
  };

  // pointer drags -----------------------------------------------------------------------------------------------
  const grab = (item: GanttItem, mode: DragMode) => (e: PointerEvent<SVGElement>) => {
    if (!item.editable || e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag({ id: item.id, mode, x0: e.clientX, days: 0 });
  };
  const follow = (e: PointerEvent<SVGElement>) => {
    if (drag) setDrag({ ...drag, days: dragDays(e.clientX - drag.x0, px, dir) });
  };
  const drop = (item: GanttItem) => () => {
    const current = drag;
    setDrag(null);
    const dates = datesOf(item);
    if (!current || !dates || current.days === 0) return;
    const next = moved(dates.start, dates.end, current.mode, current.days);
    save(item, next.start, next.end).catch((error: unknown) =>
      setAnnouncement(error instanceof Error ? error.message : t('gantt.announce.failed', { title: item.title })),
    );
  };
  const cancel = () => {
    if (drag) setAnnouncement(t('gantt.announce.cancelled', { title: titles.get(drag.id) ?? '' }));
    setDrag(null);
  };

  const geometry = (item: GanttItem, index: number) => {
    let dates = datesOf(item);
    if (dates && drag?.id === item.id) dates = moved(dates.start, dates.end, drag.mode, drag.days);
    if (!dates) return null;
    return { ...span(dates.start, dates.end, range, px, dir), y: HEADER + index * ROW + ROW / 2, dates };
  };
  const placed = shown.map((item, index) => ({ item, at: geometry(item, index) }));
  const where = new Map(placed.map((p) => [p.item.id, p.at]));

  // grid keyboard -------------------------------------------------------------------------------------------------
  const focusCell = (row: number, col: number) => {
    setActive({ row, col });
    cells.current.get(`${row}:${col}`)?.focus();
    const at = placed[row]?.at;
    const box = scroller.current;
    if (at && box && (at.x < box.scrollLeft || at.x + at.width > box.scrollLeft + box.clientWidth)) {
      box.scrollLeft = at.x - 24;
    }
  };
  const activate = (row: number, col: number) => {
    const item = shown[row];
    if (!item) return;
    if (col === 1) {
      if (item.editable) setEditing(item);
      return;
    }
    cells.current.get(`${row}:${col}`)?.querySelector<HTMLElement>('a,button')?.click();
  };
  const onGridKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const { row, col } = active;
    const last = shown.length - 1;
    const forward = dir === 'rtl' ? 'ArrowLeft' : 'ArrowRight';
    const back = dir === 'rtl' ? 'ArrowRight' : 'ArrowLeft';
    if (e.key === 'ArrowDown') focusCell(Math.min(row + 1, last), col);
    else if (e.key === 'ArrowUp') focusCell(Math.max(row - 1, 0), col);
    else if (e.key === forward) focusCell(row, 1);
    else if (e.key === back) focusCell(row, 0);
    else if (e.key === 'Home') focusCell(e.ctrlKey ? 0 : row, 0);
    else if (e.key === 'End') focusCell(e.ctrlKey ? last : row, 1);
    else if (e.key === 'Enter' || e.key === ' ') activate(row, col);
    else return;
    e.preventDefault();
  };

  const scale = ticks(range, zoom);
  const minorFormat: Intl.DateTimeFormatOptions = zoom === 'quarter' ? { month: 'short' } : { day: 'numeric' };
  const majorFormat: Intl.DateTimeFormatOptions =
    zoom === 'quarter' ? { year: 'numeric' } : { month: 'long', year: 'numeric' };
  const tickLabel = (
    tick: { day: number; days: number; date: Date },
    y: number,
    format: Intl.DateTimeFormatOptions,
    strong: boolean,
  ) => {
    const { x, width: w } = span(
      tick.date.toISOString().slice(0, 10),
      tick.date.toISOString().slice(0, 10),
      range,
      px,
      dir,
    );
    const startX = dir === 'rtl' ? x + w : x; // the period's first day, along time
    const along = dir === 'rtl' ? -1 : 1;
    const periodWidth = tick.days * px;
    if (periodWidth < 18) return null;
    return (
      <text
        key={`${y}-${tick.day}`}
        x={startX + along * 4}
        y={y}
        textAnchor={dir === 'rtl' ? 'end' : 'start'}
        className={cn('text-xs', strong ? 'fill-ink font-semibold' : 'fill-ink-secondary')}
      >
        {f.date(tick.date, { ...format, timeZone: 'UTC' })}
      </text>
    );
  };
  const boundary = (tick: { day: number }) => {
    const iso = new Date(tick.day * 86_400_000).toISOString().slice(0, 10);
    const { x, width: w } = span(iso, iso, range, px, dir);
    return dir === 'rtl' ? x + w : x;
  };
  const todayX = centreOf(today, range, px, dir);

  return (
    <div className="flex flex-col gap-3" role="region" aria-label={label}>
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label={t('gantt.zoom')} className="inline-flex gap-1">
          {ZOOMS.map((z) => (
            <Button
              key={z}
              compact
              variant={z === zoom ? 'primary' : 'secondary'}
              aria-pressed={z === zoom}
              onClick={() => onZoomChange(z)}
            >
              {t(`gantt.zoom.${z}` as MessageKey)}
            </Button>
          ))}
        </div>
        <Legend />
      </div>
      <p id={`${gridId}-help`} className="sr-only">
        {t('gantt.instructions')}
      </p>
      <div className="flex rounded-lg border border-line bg-surface">
        <div
          role="grid"
          aria-label={label}
          aria-describedby={`${gridId}-help`}
          onKeyDown={onGridKey}
          onFocus={() => setFocused(true)}
          onBlur={(e) => setFocused(e.currentTarget.contains(e.relatedTarget))}
          className="w-52 shrink-0 border-e border-line sm:w-96"
        >
          <div
            role="row"
            className="flex border-b border-line text-sm font-semibold text-ink-secondary"
            style={{ height: HEADER }}
          >
            <div role="columnheader" className="flex min-w-0 flex-1 items-end px-3 pb-2">
              {t('gantt.column.name')}
            </div>
            <div role="columnheader" className="hidden w-40 items-end px-3 pb-2 sm:flex">
              {t('gantt.column.dates')}
            </div>
          </div>
          {shown.map((item, row) => {
            const clash = conflicts.get(item.id);
            const dates = datesOf(item);
            return (
              <div
                key={item.id}
                role="row"
                className={cn('flex border-b border-line last:border-b-0', focused && active.row === row && 'bg-hover')}
                style={{ height: ROW }}
              >
                <div
                  role="gridcell"
                  ref={(el) => {
                    cells.current.set(`${row}:0`, el);
                  }}
                  tabIndex={active.row === row && active.col === 0 ? 0 : -1}
                  onFocus={() => setActive({ row, col: 0 })}
                  className={cn(
                    'flex min-w-0 flex-1 flex-col justify-center',
                    item.kind === 'task' ? 'ps-6 pe-3' : 'px-3',
                  )}
                >
                  <span className={cn('truncate', item.kind === 'phase' ? 'font-semibold text-ink' : 'text-ink')}>
                    {item.kind === 'milestone' ? (
                      <span className="sr-only">{t('gantt.legend.milestone')}: </span>
                    ) : null}
                    {renderTitle ? renderTitle(item) : item.title}
                  </span>
                  {clash ? (
                    <span
                      className="flex items-center gap-1 truncate text-xs text-danger"
                      title={t('gantt.conflict', { titles: list(clash.map((id) => titles.get(id) ?? '')) })}
                    >
                      <Icon name="alert" size={12} />
                      {t('gantt.conflict', { titles: list(clash.map((id) => titles.get(id) ?? '')) })}
                    </span>
                  ) : item.detail ? (
                    <span className="truncate text-xs text-ink-secondary">{item.detail}</span>
                  ) : null}
                  <span className="truncate text-xs text-ink-secondary sm:hidden">{datesText(dates, item.kind)}</span>
                </div>
                <div
                  role="gridcell"
                  ref={(el) => {
                    cells.current.set(`${row}:1`, el);
                  }}
                  tabIndex={active.row === row && active.col === 1 ? 0 : -1}
                  onFocus={() => setActive({ row, col: 1 })}
                  aria-label={
                    item.editable
                      ? t('gantt.editDates', { title: item.title, dates: datesText(dates, item.kind) })
                      : undefined
                  }
                  onClick={() => item.editable && setEditing(item)}
                  className={cn(
                    'flex w-10 shrink-0 items-center justify-center gap-1 px-2 text-sm text-ink-secondary sm:w-40 sm:justify-start sm:px-3',
                    item.editable && 'cursor-pointer hover:text-ink',
                  )}
                >
                  <span className="hidden truncate sm:inline">{datesText(dates, item.kind)}</span>
                  {item.editable ? <Icon name="edit" size={14} /> : null}
                </div>
              </div>
            );
          })}
        </div>
        {/* Focusable so the keyboard can scroll it (the grid also scrolls it to the focused row's bar). */}
        <div
          ref={scroller}
          dir="ltr"
          role="group"
          tabIndex={0}
          aria-label={t('gantt.chart')}
          className="min-w-0 flex-1 overflow-x-auto"
        >
          <svg width={width} height={height} aria-hidden="true" className="block select-none">
            <defs>
              <marker
                id={`${gridId}-arrow`}
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M0,0 L8,4 L0,8 z" className="fill-ink-secondary" />
              </marker>
              <marker
                id={`${gridId}-clash`}
                viewBox="0 0 8 8"
                refX="7"
                refY="4"
                markerWidth="7"
                markerHeight="7"
                orient="auto-start-reverse"
              >
                <path d="M0,0 L8,4 L0,8 z" className="fill-danger" />
              </marker>
            </defs>
            {/* header and period lines */}
            {scale.minor.map((tick) => (
              <line
                key={`m${tick.day}`}
                x1={boundary(tick)}
                x2={boundary(tick)}
                y1={HEADER / 2}
                y2={height}
                className="stroke-chart-grid"
              />
            ))}
            {scale.major.map((tick) => (
              <line
                key={`M${tick.day}`}
                x1={boundary(tick)}
                x2={boundary(tick)}
                y1={0}
                y2={height}
                className="stroke-chart-axis"
              />
            ))}
            {scale.major.map((tick) => tickLabel(tick, 18, majorFormat, true))}
            {scale.minor.map((tick) => tickLabel(tick, 40, minorFormat, false))}
            <line x1={0} x2={width} y1={HEADER - 0.5} y2={HEADER - 0.5} className="stroke-chart-axis" />
            {shown.map((item, row) => (
              <line
                key={`r${item.id}`}
                x1={0}
                x2={width}
                y1={HEADER + (row + 1) * ROW - 0.5}
                y2={HEADER + (row + 1) * ROW - 0.5}
                className="stroke-chart-grid"
              />
            ))}
            {focused && active.row < shown.length ? (
              <rect x={0} y={HEADER + active.row * ROW} width={width} height={ROW - 1} className="fill-hover" />
            ) : null}
            {/* today */}
            <line x1={todayX} x2={todayX} y1={HEADER} y2={height} className="stroke-brand" strokeWidth={2} />
            {/* dependency arrows */}
            {placed.flatMap(({ item, at }) =>
              !at
                ? []
                : (item.dependsOn ?? []).flatMap((from) => {
                    const source = where.get(from);
                    if (!source) return [];
                    const clash = conflicts.get(item.id)?.includes(from);
                    return [
                      <path
                        key={`${from}>${item.id}`}
                        d={arrowPath(source, at, dir)}
                        fill="none"
                        strokeWidth={clash ? 2 : 1.5}
                        className={clash ? 'stroke-danger' : 'stroke-ink-secondary'}
                        markerEnd={`url(#${gridId}-${clash ? 'clash' : 'arrow'})`}
                      />,
                    ];
                  }),
            )}
            {/* bars */}
            {placed.map(({ item, at }) => {
              if (!at) return null;
              const handlers = { onPointerMove: follow, onPointerUp: drop(item), onPointerCancel: cancel };
              const dragging = drag?.id === item.id;
              if (item.kind === 'milestone') {
                const cx = at.x + at.width / 2;
                const r = 9;
                return (
                  <path
                    key={item.id}
                    d={`M${cx},${at.y - r} L${cx + r},${at.y} L${cx},${at.y + r} L${cx - r},${at.y} z`}
                    className={cn(
                      item.done ? 'fill-success' : 'fill-warning',
                      'stroke-surface',
                      item.editable && 'cursor-grab touch-none',
                      dragging && 'cursor-grabbing',
                    )}
                    strokeWidth={2}
                    onPointerDown={grab(item, 'move')}
                    {...handlers}
                  />
                );
              }
              if (item.kind === 'phase') {
                return (
                  <rect
                    key={item.id}
                    x={at.x}
                    y={at.y - 4}
                    width={at.width}
                    height={8}
                    rx={2}
                    className="fill-ink-secondary"
                  />
                );
              }
              const clash = conflicts.has(item.id);
              return (
                <g key={item.id} className={cn(item.editable && 'touch-none')}>
                  <rect
                    x={at.x}
                    y={at.y - BAR / 2}
                    width={at.width}
                    height={BAR}
                    rx={4}
                    className={cn(
                      item.done ? 'fill-success' : item.muted ? 'fill-ink-disabled' : 'fill-brand',
                      clash ? 'stroke-danger' : 'stroke-surface',
                      item.editable && (dragging ? 'cursor-grabbing' : 'cursor-grab'),
                      dragging && 'opacity-80',
                    )}
                    strokeWidth={clash ? 2.5 : 1}
                    onPointerDown={grab(item, 'move')}
                    {...handlers}
                  />
                  {item.editable
                    ? (['start', 'end'] as const).map((edge) => {
                        const atLeft = (edge === 'start') === (dir === 'ltr');
                        return (
                          <rect
                            key={edge}
                            x={atLeft ? at.x - 3 : at.x + at.width - 5}
                            y={at.y - BAR / 2}
                            width={8}
                            height={BAR}
                            className="cursor-ew-resize fill-transparent"
                            onPointerDown={grab(item, edge)}
                            {...handlers}
                          />
                        );
                      })
                    : null}
                </g>
              );
            })}
          </svg>
        </div>
      </div>
      <p aria-live="polite" className="sr-only">
        {announcement}
      </p>
      {editing ? (
        <DatesDialog
          item={editing}
          conflictsWith={(start) =>
            violations([
              ...shown.filter((i) => i.id !== editing.id).map((i) => ({ id: i.id, end: datesOf(i)?.end })),
              { id: editing.id, start, dependsOn: editing.dependsOn },
            ])
              .get(editing.id)
              ?.map((id) => titles.get(id) ?? '') ?? []
          }
          onClose={() => setEditing(null)}
          onSave={(start, end) => save(editing, start, end)}
        />
      ) : null}
    </div>
  );
}

/** "A, B and C" in the reader's language. */
function useList(): (items: string[]) => string {
  const { locale } = useI18n();
  return (items) => new Intl.ListFormat(locale, { type: 'conjunction' }).format(items);
}

function Legend() {
  const { t } = useI18n();
  const swatch = (child: ReactNode) => (
    <svg width={22} height={14} aria-hidden="true" className="shrink-0">
      {child}
    </svg>
  );
  const entries: [MessageKey, ReactNode][] = [
    ['gantt.legend.task', <rect x={1} y={3} width={20} height={8} rx={2} className="fill-brand" />],
    ['gantt.legend.done', <rect x={1} y={3} width={20} height={8} rx={2} className="fill-success" />],
    ['gantt.legend.phase', <rect x={1} y={5} width={20} height={4} rx={1} className="fill-ink-secondary" />],
    ['gantt.legend.milestone', <path d="M11,1 L17,7 L11,13 L5,7 z" className="fill-warning" />],
    [
      'gantt.legend.conflict',
      <rect x={1} y={3} width={20} height={8} rx={2} className="fill-brand stroke-danger" strokeWidth={2} />,
    ],
    ['gantt.legend.today', <line x1={11} x2={11} y1={0} y2={14} className="stroke-brand" strokeWidth={2} />],
  ];
  return (
    <ul
      className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-ink-secondary"
      aria-label={t('gantt.legend')}
    >
      {entries.map(([key, shape]) => (
        <li key={key} className="flex items-center gap-1.5">
          {swatch(shape)}
          {t(key)}
        </li>
      ))}
    </ul>
  );
}

function DatesDialog({
  item,
  conflictsWith,
  onClose,
  onSave,
}: {
  item: GanttItem;
  conflictsWith: (start: string) => string[];
  onClose: () => void;
  onSave: (start: string, end: string) => Promise<void>;
}) {
  const { t } = useI18n();
  const list = useList();
  const milestone = item.kind === 'milestone';
  const initial = datesOf(item);
  const [start, setStart] = useState(initial?.start ?? '');
  const [end, setEnd] = useState(initial?.end ?? '');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const first = milestone ? end : start;
  const backwards = Boolean(!milestone && start && end && end < start);
  const clashes = first ? conflictsWith(first) : [];
  const submit = async () => {
    if (!first || !end || backwards) return;
    setBusy(true);
    setError('');
    try {
      await onSave(first, end);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : t('gantt.announce.failed', { title: item.title }));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('gantt.dialog.title', { title: item.title })}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {milestone ? null : (
          <TextField
            label={t('gantt.start')}
            type="date"
            required
            value={start}
            onChange={(e) => setStart(e.target.value)}
          />
        )}
        <TextField
          label={milestone ? t('gantt.date') : t('gantt.end')}
          type="date"
          required
          value={end}
          onChange={(e) => setEnd(e.target.value)}
          error={backwards ? t('gantt.endsBeforeStart') : undefined}
        />
        {clashes.length ? (
          <p className="flex items-start gap-2 rounded-md border border-warning-border bg-warning-bg p-3 text-sm text-warning">
            <Icon name="alert" size={16} />
            {t('gantt.conflictWarning', { titles: list(clashes) })}
          </p>
        ) : null}
        {error ? (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={busy} disabled={!first || !end || backwards}>
            {t('gantt.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
