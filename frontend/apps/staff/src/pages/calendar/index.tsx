/**
 * The calendar (S1.5b; ADR-0026): task deadlines, milestones, campaign periods and leave in a month grid or a
 * list, on FullCalendar's MIT plugins themed with our tokens. Each source keeps its own reach: delivery items come
 * from GET /delivery/calendar, leave from one's own requests and, for approvers, the team's. The toolbar is ours
 * (labels, keyboard, RTL); events are links, so the keyboard reaches them and opens the record.
 */
import FullCalendar, { type CalendarRef, type EventInput } from '@fullcalendar/react';
import dayGridPlugin from '@fullcalendar/react/daygrid';
import listPlugin from '@fullcalendar/react/list';
import arLocale from '@fullcalendar/react/locales/ar';
import enGbLocale from '@fullcalendar/react/locales/en-gb';
import classicTheme from '@fullcalendar/react/themes/classic';
import '@fullcalendar/react/skeleton.css';
import '@fullcalendar/react/themes/classic/theme.css';
import { $api } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Icon } from '@northstar/ui';
import { useNavigate } from '@tanstack/react-router';
import { useRef, useState } from 'react';

import './calendar.css';

type Kind = 'task' | 'milestone' | 'campaign' | 'leave';
type View = 'dayGridMonth' | 'listMonth';

/** Colour by kind (tokens only), always with words: the kind is spoken and shown in the legend. */
const COLORS: Record<Kind, { color: string; contrast: string }> = {
  task: { color: 'var(--ns-color-brand-primary)', contrast: 'var(--ns-color-brand-on)' },
  milestone: { color: 'var(--ns-color-warning-text)', contrast: 'var(--ns-color-bg-surface)' },
  campaign: { color: 'var(--ns-color-info-text)', contrast: 'var(--ns-color-bg-surface)' },
  leave: { color: 'var(--ns-color-text-secondary)', contrast: 'var(--ns-color-bg-surface)' },
};
const KINDS: Kind[] = ['task', 'milestone', 'campaign', 'leave'];
/** Egyptian Arabic, as everywhere else in the app (Arabic-Indic digits, ar-EG month names). */
const AR = { ...arLocale, code: 'ar-EG' };

function nextDay(iso: string): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

function isoDay(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

export function CalendarPage() {
  const { t, locale, dir } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const calendar = useRef<CalendarRef>(null);
  const [view, setView] = useState<View>(() => (window.innerWidth < 640 ? 'listMonth' : 'dayGridMonth'));
  const [range, setRange] = useState<{ from: string; to: string } | null>(null);
  const [title, setTitle] = useState('');
  const [mine, setMine] = useState(false);
  const [shown, setShown] = useState<Record<Kind, boolean>>({
    task: true,
    milestone: true,
    campaign: true,
    leave: true,
  });

  const seesDelivery = ['delivery.tasks:read', 'delivery.projects:read', 'delivery.projects:manage'].some((p) =>
    can(p),
  );
  const seesOwnLeave = can('people.leave:request') || can('people.leave:approve');
  const seesTeamLeave = can('people.leave:approve');
  const delivery = $api.useQuery(
    'get',
    '/api/v1/delivery/calendar',
    { params: { query: { from: range?.from ?? null, to: range?.to ?? null, 'filter[mine]': mine } } },
    { enabled: seesDelivery && range !== null },
  );
  const ownLeave = $api.useQuery('get', '/api/v1/leave/requests', {}, { enabled: seesOwnLeave });
  const teamLeave = $api.useQuery(
    'get',
    '/api/v1/leave/team',
    { params: { query: { from: range?.from ?? null, to: range?.to ?? null } } },
    { enabled: seesTeamLeave && !mine && range !== null },
  );

  const kindLabel = (kind: Kind) => t(`calendar.kind.${kind}` as MessageKey);
  const events: EventInput[] = [];
  for (const item of delivery.data ?? []) {
    const kind = item.kind as Kind;
    if (!shown[kind]) continue;
    const deadline = kind !== 'campaign';
    events.push({
      id: `${kind}-${item.id}`,
      title: item.title,
      start: deadline ? item.end : item.start,
      end: nextDay(item.end),
      allDay: true,
      url: kind === 'task' ? `/tasks/${item.id}` : kind === 'milestone' ? `/projects/${item.project_id}` : '/campaigns',
      color: COLORS[kind].color,
      contrastColor: COLORS[kind].contrast,
      extendedProps: { kind, done: item.status === 'done' },
    });
  }
  if (shown.leave) {
    const seen = new Set<string>();
    for (const r of [...(ownLeave.data ?? []), ...(mine ? [] : (teamLeave.data ?? []))]) {
      if (seen.has(r.id) || !['pending', 'approved'].includes(r.status)) continue;
      seen.add(r.id);
      const type = locale === 'ar' ? r.type_name_ar || r.type_name_en : r.type_name_en || r.type_name_ar;
      events.push({
        id: `leave-${r.id}`,
        title: `${r.person} · ${type}`,
        start: r.start_date,
        end: nextDay(r.end_date),
        allDay: true,
        url: '/leave',
        color: COLORS.leave.color,
        contrastColor: COLORS.leave.contrast,
        extendedProps: { kind: 'leave', pending: r.status === 'pending' },
      });
    }
  }

  const api = () => calendar.current?.getApi();
  const changeView = (next: View) => {
    setView(next);
    api()?.changeView(next);
  };

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-heading-lg font-semibold">{t('calendar.title')}</h1>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button compact aria-label={t('calendar.previous')} onClick={() => api()?.prev()}>
            <Icon name="chevronPrevious" />
          </Button>
          <Button compact onClick={() => api()?.today()}>
            {t('calendar.today')}
          </Button>
          <Button compact aria-label={t('calendar.next')} onClick={() => api()?.next()}>
            <Icon name="chevronNext" />
          </Button>
          <h2 aria-live="polite" className="ms-2 text-heading-sm font-semibold">
            {title}
          </h2>
        </div>
        <div role="group" aria-label={t('calendar.view')} className="inline-flex gap-1">
          {(['dayGridMonth', 'listMonth'] as const).map((v) => (
            <Button
              key={v}
              compact
              variant={v === view ? 'primary' : 'secondary'}
              aria-pressed={v === view}
              onClick={() => changeView(v)}
            >
              {t(v === 'dayGridMonth' ? 'calendar.view.month' : 'calendar.view.list')}
            </Button>
          ))}
        </div>
      </div>
      <fieldset className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <legend className="sr-only">{t('calendar.show')}</legend>
        {KINDS.filter((k) => (k === 'leave' ? seesOwnLeave || seesTeamLeave : seesDelivery)).map((kind) => (
          <label key={kind} className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={shown[kind]}
              onChange={(e) => setShown({ ...shown, [kind]: e.target.checked })}
            />
            <span
              aria-hidden="true"
              className="inline-block size-3 rounded-sm"
              style={{ background: COLORS[kind].color }}
            />
            {kindLabel(kind)}
          </label>
        ))}
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
          {t('calendar.onlyMine')}
        </label>
      </fieldset>
      {delivery.isError || ownLeave.isError || teamLeave.isError ? (
        <p role="alert" className="text-danger">
          {t('calendar.partial')}
        </p>
      ) : null}
      <div className="ns-calendar">
        <FullCalendar
          ref={calendar}
          plugins={[dayGridPlugin, listPlugin, classicTheme]}
          initialView={view}
          headerToolbar={false}
          direction={dir}
          locale={locale === 'ar' ? AR : enGbLocale}
          height="auto"
          dayMaxEvents={3}
          events={events}
          noEventsText={t('calendar.empty')}
          datesSet={(info) => {
            const last = new Date(info.end);
            last.setDate(last.getDate() - 1);
            setRange({ from: isoDay(info.start), to: isoDay(last) });
            setTitle(info.view.title);
          }}
          eventContent={(info) => {
            const kind = info.event.extendedProps.kind as Kind;
            const suffix = info.event.extendedProps.pending ? ` (${t('calendar.pending')})` : '';
            return (
              <span className="truncate px-1">
                <span className="sr-only">{kindLabel(kind)}: </span>
                {kind === 'milestone' ? '◆ ' : ''}
                {info.event.extendedProps.done ? '✓ ' : ''}
                <bdi>{info.event.title}</bdi>
                {suffix}
              </span>
            );
          }}
          eventClick={(info) => {
            info.jsEvent.preventDefault();
            if (info.event.url) void navigate({ to: info.event.url });
          }}
        />
      </div>
    </div>
  );
}
