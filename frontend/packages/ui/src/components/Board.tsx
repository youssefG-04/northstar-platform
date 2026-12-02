/**
 * Board (kanban; FRONTEND_COMPONENT_SPECIFICATION §2.7) on dnd-kit. Every drag has alternatives (WCAG 2.5.7): a
 * "Move to" menu on each card, and the keyboard: focus a card's handle, Space to pick up, Left/Right to move
 * between columns (mirrored in RTL), Space to drop, Escape to cancel. Each step is announced to screen readers.
 * Guarded moves (for example Won or Lost) are the caller's: `onMove` may open a dialog instead of moving.
 */
import {
  DndContext,
  KeyboardCode,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
  type KeyboardCoordinateGetter,
} from '@dnd-kit/core';
import { CSS } from '@dnd-kit/utilities';
import { useI18n } from '@northstar/i18n';
import { useMemo, type ReactNode } from 'react';

import { cn } from '../cn';
import { Button } from './Button';
import { Icon } from './icons';
import { Menu } from './Menu';

export interface BoardColumn<T> {
  id: string;
  title: string;
  summary?: ReactNode;
  items: T[];
}

export interface BoardProps<T> {
  label: string;
  columns: BoardColumn<T>[];
  getId: (item: T) => string;
  getTitle: (item: T) => string;
  renderCard: (item: T) => ReactNode;
  canMove?: (item: T) => boolean;
  onMove: (item: T, toColumnId: string) => void;
}

/** Keyboard: Left/Right jump to the neighbouring column (by visual position, so RTL mirrors naturally). */
const columnJumps: KeyboardCoordinateGetter = (event, { context }) => {
  const { active, collisionRect, droppableRects, droppableContainers } = context;
  if (!active || !collisionRect) return undefined;
  const direction = event.code === KeyboardCode.Right ? 1 : event.code === KeyboardCode.Left ? -1 : 0;
  if (!direction) return undefined;
  event.preventDefault();
  const centre = collisionRect.left + collisionRect.width / 2;
  const targets = droppableContainers
    .getEnabled()
    .map((c) => droppableRects.get(c.id))
    .filter((r): r is NonNullable<typeof r> => Boolean(r))
    .filter((r) => (direction > 0 ? r.left > centre : r.left + r.width < centre))
    .sort((a, b) => (direction > 0 ? a.left - b.left : b.left - a.left));
  const next = targets[0];
  if (!next) return undefined;
  return { x: next.left + next.width / 2 - collisionRect.width / 2, y: next.top + 48 };
};

function Card<T>({
  item,
  props,
  columns,
  column,
}: {
  item: T;
  props: BoardProps<T>;
  columns: BoardColumn<T>[];
  column: BoardColumn<T>;
}) {
  const { t } = useI18n();
  const id = props.getId(item);
  const movable = props.canMove ? props.canMove(item) : true;
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({
    id,
    data: { item, from: column.id },
    disabled: !movable,
  });
  const title = props.getTitle(item);
  return (
    <li
      ref={setNodeRef}
      style={{ transform: CSS.Translate.toString(transform) }}
      className={cn(
        'flex gap-2 rounded-md border border-line bg-raised p-3 shadow-1',
        isDragging && 'relative z-10 opacity-80 shadow-3',
      )}
    >
      {movable ? (
        <button
          type="button"
          className="mt-0.5 h-6 shrink-0 cursor-grab touch-none rounded-sm px-0.5 text-ink-muted hover:bg-hover"
          aria-label={t('board.handle', { title })}
          {...attributes}
          {...listeners}
        >
          <Icon name="grip" size={16} />
        </button>
      ) : null}
      <div className="min-w-0 flex-1">{props.renderCard(item)}</div>
      {movable ? (
        <Menu
          label={t('board.moveTo', { title })}
          trigger={
            <Button variant="ghost" compact aria-label={t('board.moveTo', { title })}>
              <Icon name="chevronDown" />
            </Button>
          }
          items={columns
            .filter((c) => c.id !== column.id)
            .map((c) => ({ key: c.id, label: c.title, onSelect: () => props.onMove(item, c.id) }))}
        />
      ) : null}
    </li>
  );
}

function Column<T>({
  column,
  props,
  columns,
}: {
  column: BoardColumn<T>;
  props: BoardProps<T>;
  columns: BoardColumn<T>[];
}) {
  const { setNodeRef, isOver } = useDroppable({ id: column.id });
  const headingId = `board-col-${column.id}`;
  return (
    <section
      ref={setNodeRef}
      aria-labelledby={headingId}
      className={cn(
        'flex w-72 shrink-0 flex-col gap-2 rounded-lg border border-line bg-subtle p-2',
        isOver && 'border-brand bg-brand-subtle',
      )}
    >
      <header className="flex flex-col gap-0.5 px-1 py-1">
        <h2 id={headingId} className="text-sm font-semibold text-ink">
          {column.title}
        </h2>
        {column.summary ? <div className="text-sm text-ink-secondary">{column.summary}</div> : null}
      </header>
      <ul className="flex min-h-16 flex-col gap-2">
        {column.items.map((item) => (
          <Card key={props.getId(item)} item={item} props={props} columns={columns} column={column} />
        ))}
      </ul>
    </section>
  );
}

export function Board<T>(props: BoardProps<T>) {
  const { t } = useI18n();
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: columnJumps }),
  );
  const titles = useMemo(() => new Map(props.columns.map((c) => [c.id, c.title])), [props.columns]);
  const itemTitle = (data: unknown) => {
    const item = (data as { item?: T } | undefined)?.item;
    return item === undefined ? '' : props.getTitle(item);
  };
  const announcements: Announcements = {
    onDragStart: ({ active }) => t('board.announce.start', { title: itemTitle(active.data.current) }),
    onDragOver: ({ active, over }) =>
      over
        ? t('board.announce.over', { title: itemTitle(active.data.current), column: titles.get(String(over.id)) ?? '' })
        : t('board.announce.outside', { title: itemTitle(active.data.current) }),
    onDragEnd: ({ active, over }) =>
      over
        ? t('board.announce.drop', { title: itemTitle(active.data.current), column: titles.get(String(over.id)) ?? '' })
        : t('board.announce.cancel', { title: itemTitle(active.data.current) }),
    onDragCancel: ({ active }) => t('board.announce.cancel', { title: itemTitle(active.data.current) }),
  };
  const end = ({ active, over }: DragEndEvent) => {
    const data = active.data.current as { item: T; from: string } | undefined;
    if (!data || !over || String(over.id) === data.from) return;
    props.onMove(data.item, String(over.id));
  };
  return (
    <DndContext
      sensors={sensors}
      onDragEnd={end}
      accessibility={{ announcements, screenReaderInstructions: { draggable: t('board.instructions') } }}
    >
      <div role="region" aria-label={props.label} className="flex gap-3 overflow-x-auto pb-2">
        {props.columns.map((column) => (
          <Column key={column.id} column={column} props={props} columns={props.columns} />
        ))}
      </div>
    </DndContext>
  );
}
