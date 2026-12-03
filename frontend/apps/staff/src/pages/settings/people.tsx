/**
 * People settings (S1.1): the organization structure for every function (people.structure), positions,
 * seniorities and skills, and the working calendar (work weeks with start dates, holidays; N-21).
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, Icon, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { StructureSection, unitName } from '../org/structure';

type Skill = Schemas['SkillOut'];
type Position = Schemas['PositionOut'];
type Seniority = Schemas['SeniorityOut'];

function Section({
  id,
  title,
  help,
  action,
  children,
}: {
  id: string;
  title: string;
  help?: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id={id} className="text-heading-sm font-semibold">
          {title}
        </h2>
        {action}
      </div>
      {help ? <p className="text-sm text-ink-muted">{help}</p> : null}
      {children}
    </section>
  );
}

function useSaver(onDone?: () => void) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      setErrors({});
      await queryClient.invalidateQueries();
      onDone?.();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return { save, failure, errors };
}

function Failure({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="text-danger">
      {message}
    </p>
  ) : null;
}

export function StructureSettingsPage() {
  const { t } = useI18n();
  return (
    <>
      <h1 className="mb-2 text-heading-lg font-semibold">{t('structure.pageTitle')}</h1>
      <p className="mb-6 text-ink-secondary">{t('structure.help')}</p>
      <StructureSection scope="organization" headingId="org-structure" />
    </>
  );
}

// taxonomy ----------------------------------------------------------------------------------------------------

type Editable =
  | { kind: 'skill'; row: Skill | null }
  | { kind: 'position'; row: Position | null }
  | { kind: 'seniority'; row: Seniority | null };

function TaxonomyDialog({ editing, skills, onClose }: { editing: Editable; skills: Skill[]; onClose: () => void }) {
  const { t, locale } = useI18n();
  const row = editing.row;
  const [form, setForm] = useState({
    name_en: row?.name_en ?? '',
    name_ar: row?.name_ar ?? '',
    category: editing.kind === 'skill' ? (editing.row?.category ?? '') : '',
    rank: editing.kind === 'seniority' ? String(editing.row?.rank ?? 0) : '0',
    required: editing.kind === 'position' ? (editing.row?.required_skill_ids ?? []) : [],
    archived: row?.archived ?? false,
  });
  const { save, failure, errors } = useSaver(onClose);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const names = { name_en: form.name_en, name_ar: form.name_ar, archived: form.archived };
    void save(() => {
      if (editing.kind === 'skill') {
        const body = { ...names, category: form.category };
        return editing.row
          ? api.PATCH('/api/v1/people-settings/skills/{skill_id}', {
              params: { path: { skill_id: editing.row.id } },
              body,
            })
          : api.POST('/api/v1/people-settings/skills', { body });
      }
      if (editing.kind === 'position') {
        const body = { ...names, required_skill_ids: form.required };
        return editing.row
          ? api.PUT('/api/v1/people-settings/positions/{position_id}', {
              params: { path: { position_id: editing.row.id } },
              body,
            })
          : api.POST('/api/v1/people-settings/positions', { body });
      }
      const body = { ...names, rank: Number(form.rank) };
      return editing.row
        ? api.PATCH('/api/v1/people-settings/seniorities/{seniority_id}', {
            params: { path: { seniority_id: editing.row.id } },
            body,
          })
        : api.POST('/api/v1/people-settings/seniorities', { body });
    });
  };
  const title = t(`peopleSettings.${editing.kind}.${row ? 'edit' : 'new'}` as MessageKey);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={title}>
      <form className="flex flex-col gap-4" noValidate onSubmit={submit}>
        <TextField
          id="tx-en"
          label={t('catalogue.nameEn')}
          value={form.name_en}
          error={errors.name_en}
          onChange={(e) => setForm({ ...form, name_en: e.target.value })}
        />
        <TextField
          id="tx-ar"
          label={t('catalogue.nameAr')}
          dir="rtl"
          value={form.name_ar}
          onChange={(e) => setForm({ ...form, name_ar: e.target.value })}
        />
        {editing.kind === 'skill' ? (
          <TextField
            id="tx-category"
            label={t('catalogue.category')}
            value={form.category}
            onChange={(e) => setForm({ ...form, category: e.target.value })}
          />
        ) : null}
        {editing.kind === 'seniority' ? (
          <TextField
            id="tx-rank"
            inputMode="numeric"
            label={t('peopleSettings.rank')}
            value={form.rank}
            error={errors.rank}
            onChange={(e) => setForm({ ...form, rank: e.target.value })}
          />
        ) : null}
        {editing.kind === 'position' ? (
          <fieldset className="flex flex-col gap-2">
            <legend className="font-medium">{t('peopleSettings.requiredSkills')}</legend>
            {skills
              .filter((s) => !s.archived)
              .map((s) => (
                <label key={s.id} htmlFor={`req-${s.id}`} className="flex items-center gap-2">
                  <input
                    id={`req-${s.id}`}
                    type="checkbox"
                    checked={form.required.includes(s.id)}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        required: e.target.checked ? [...form.required, s.id] : form.required.filter((x) => x !== s.id),
                      })
                    }
                  />
                  <bdi>{unitName(s, locale)}</bdi>
                </label>
              ))}
          </fieldset>
        ) : null}
        {row ? (
          <label htmlFor="tx-archived" className="flex items-center gap-2">
            <input
              id="tx-archived"
              type="checkbox"
              checked={form.archived}
              onChange={(e) => setForm({ ...form, archived: e.target.checked })}
            />
            {t('peopleSettings.archived')}
          </label>
        ) : null}
        <Failure message={failure} />
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function NamedList<T extends { id: string; name_en: string; name_ar: string; archived: boolean }>({
  rows,
  extra,
  onEdit,
  canEdit,
}: {
  rows: T[];
  extra?: (row: T) => string;
  onEdit: (row: T) => void;
  canEdit: boolean;
}) {
  const { t, locale } = useI18n();
  if (rows.length === 0) return <p className="text-ink-muted">{t('peopleSettings.empty')}</p>;
  return (
    <ul className="flex flex-col divide-y divide-line">
      {rows.map((r) => (
        <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
          <span>
            <bdi className={r.archived ? 'text-ink-muted line-through' : 'font-medium'}>{unitName(r, locale)}</bdi>
            {extra ? <span className="ms-2 text-sm text-ink-muted">{extra(r)}</span> : null}
          </span>
          {canEdit ? (
            <Button compact onClick={() => onEdit(r)}>
              <Icon name="edit" />
              {t('client.edit')}
            </Button>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

export function PeopleSettingsPage() {
  const { t, locale } = useI18n();
  const { can } = useAuth();
  const skills = $api.useQuery('get', '/api/v1/people-settings/skills');
  const positions = $api.useQuery('get', '/api/v1/people-settings/positions');
  const seniorities = $api.useQuery('get', '/api/v1/people-settings/seniorities');
  const [editing, setEditing] = useState<Editable | null>(null);
  const manageProfiles = can('people.profiles:manage');
  const manageSkills = can('people.development:manage');
  const skillName = (id: string) => {
    const s = (skills.data ?? []).find((x) => x.id === id);
    return s ? unitName(s, locale) : '';
  };
  const add = (kind: Editable['kind'], allowed: boolean) =>
    allowed ? (
      <Button onClick={() => setEditing({ kind, row: null } as Editable)}>
        <Icon name="plus" />
        {t(`peopleSettings.${kind}.new` as MessageKey)}
      </Button>
    ) : null;
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('peopleSettings.title')}</h1>
      <div className="flex flex-col gap-6">
        <Section id="ps-positions" title={t('peopleSettings.positions')} action={add('position', manageProfiles)}>
          <NamedList
            rows={positions.data ?? []}
            canEdit={manageProfiles}
            extra={(p) =>
              p.required_skill_ids
                .map(skillName)
                .filter(Boolean)
                .join(locale === 'ar' ? '، ' : ', ')
            }
            onEdit={(row) => setEditing({ kind: 'position', row })}
          />
        </Section>
        <Section id="ps-seniorities" title={t('peopleSettings.seniorities')} action={add('seniority', manageProfiles)}>
          <NamedList
            rows={seniorities.data ?? []}
            canEdit={manageProfiles}
            onEdit={(row) => setEditing({ kind: 'seniority', row })}
          />
        </Section>
        <Section
          id="ps-skills"
          title={t('peopleSettings.skills')}
          help={t('peopleSettings.skillsHelp')}
          action={add('skill', manageSkills)}
        >
          <NamedList
            rows={skills.data ?? []}
            canEdit={manageSkills}
            extra={(s) => s.category}
            onEdit={(row) => setEditing({ kind: 'skill', row })}
          />
        </Section>
      </div>
      {editing ? (
        <TaxonomyDialog editing={editing} skills={skills.data ?? []} onClose={() => setEditing(null)} />
      ) : null}
    </>
  );
}

// working calendar --------------------------------------------------------------------------------------------

const WEEK_ORDER = [6, 0, 1, 2, 3, 4, 5]; // shown from Sunday (Python weekday numbers: Monday = 0)

export function CalendarSettingsPage() {
  const { t, date, number, locale } = useI18n();
  const { can } = useAuth();
  const manage = can('org.settings:manage');
  const weeks = $api.useQuery('get', '/api/v1/calendar/work-weeks');
  const holidays = $api.useQuery('get', '/api/v1/calendar/holidays', { params: { query: {} } });
  const entities = $api.useQuery('get', '/api/v1/finance/legal-entities');
  const [week, setWeek] = useState({ valid_from: '', days: [6, 0, 1, 2, 3], hours: '8' });
  const [holiday, setHoliday] = useState({ date: '', name_en: '', name_ar: '', legal_entity_id: '' });
  const weekSaver = useSaver(() => setWeek({ valid_from: '', days: [6, 0, 1, 2, 3], hours: '8' }));
  const holidaySaver = useSaver(() => setHoliday({ date: '', name_en: '', name_ar: '', legal_entity_id: '' }));
  const entityName = (id: string | null | undefined) => {
    const e = (entities.data ?? []).find((x) => x.id === id);
    return e ? unitName(e, locale) : '';
  };
  const dayName = (d: number) => t(`calendar.day.${d}` as MessageKey);
  return (
    <>
      <h1 className="mb-2 text-heading-lg font-semibold">{t('calendar.title')}</h1>
      <p className="mb-6 text-ink-secondary">{t('calendar.help')}</p>
      <div className="flex flex-col gap-6">
        <Section id="cal-weeks" title={t('calendar.workWeeks')}>
          <ul className="flex flex-col divide-y divide-line">
            {(weeks.data ?? []).map((w) => (
              <li key={w.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>
                  <span className="font-medium">{t('calendar.from', { date: date(w.valid_from) })}</span>
                  <span className="ms-2 text-ink-secondary">
                    {WEEK_ORDER.filter((d) => w.days.includes(d))
                      .map(dayName)
                      .join(locale === 'ar' ? '، ' : ', ')}{' '}
                    ·{' '}
                    {t('calendar.hoursPerDay', { hours: number(w.minutes_per_day / 60, { maximumFractionDigits: 2 }) })}
                  </span>
                </span>
                {manage && !w.in_force_since ? (
                  <Button
                    compact
                    variant="ghost"
                    onClick={() =>
                      void weekSaver.save(() =>
                        api.DELETE('/api/v1/calendar/work-weeks/{policy_id}', {
                          params: { path: { policy_id: w.id } },
                        }),
                      )
                    }
                  >
                    <Icon name="close" />
                    {t('calendar.remove')}
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
          {manage ? (
            <form
              className="flex flex-col gap-3 border-t border-line pt-3"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                void weekSaver.save(() =>
                  api.POST('/api/v1/calendar/work-weeks', {
                    body: {
                      valid_from: week.valid_from,
                      days: week.days,
                      minutes_per_day: Math.round(Number(week.hours) * 60),
                    },
                  }),
                );
              }}
            >
              <h3 className="font-semibold">{t('calendar.newWorkWeek')}</h3>
              <div className="grid gap-3 sm:grid-cols-2">
                <TextField
                  id="ww-from"
                  type="date"
                  label={t('calendar.startsOn')}
                  value={week.valid_from}
                  error={weekSaver.errors.valid_from}
                  onChange={(e) => setWeek({ ...week, valid_from: e.target.value })}
                />
                <TextField
                  id="ww-hours"
                  inputMode="decimal"
                  label={t('calendar.hours')}
                  value={week.hours}
                  error={weekSaver.errors.minutes_per_day}
                  onChange={(e) => setWeek({ ...week, hours: e.target.value })}
                />
              </div>
              <fieldset className="flex flex-wrap gap-4">
                <legend className="mb-1 font-medium">{t('calendar.workingDays')}</legend>
                {WEEK_ORDER.map((d) => (
                  <label key={d} htmlFor={`ww-day-${d}`} className="flex items-center gap-2">
                    <input
                      id={`ww-day-${d}`}
                      type="checkbox"
                      checked={week.days.includes(d)}
                      onChange={(e) =>
                        setWeek({
                          ...week,
                          days: e.target.checked ? [...week.days, d] : week.days.filter((x) => x !== d),
                        })
                      }
                    />
                    {dayName(d)}
                  </label>
                ))}
              </fieldset>
              <Failure message={weekSaver.failure} />
              <Button type="submit" className="self-start">
                <Icon name="plus" />
                {t('calendar.addWorkWeek')}
              </Button>
            </form>
          ) : null}
        </Section>
        <Section id="cal-holidays" title={t('calendar.holidays')}>
          {(holidays.data ?? []).length === 0 ? (
            <p className="text-ink-muted">{t('calendar.noHolidays')}</p>
          ) : (
            <ul className="flex flex-col divide-y divide-line">
              {(holidays.data ?? []).map((h) => (
                <li key={h.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>
                    <span className="font-medium">{date(h.date)}</span> · <bdi>{unitName(h, locale)}</bdi>
                    <span className="ms-2 text-sm text-ink-muted">
                      {h.legal_entity_id ? <bdi>{entityName(h.legal_entity_id)}</bdi> : t('calendar.wholeOrganization')}
                    </span>
                  </span>
                  {manage && !h.past ? (
                    <Button
                      compact
                      variant="ghost"
                      onClick={() =>
                        void holidaySaver.save(() =>
                          api.DELETE('/api/v1/calendar/holidays/{holiday_id}', {
                            params: { path: { holiday_id: h.id } },
                          }),
                        )
                      }
                    >
                      <Icon name="close" />
                      {t('calendar.remove')}
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          {manage ? (
            <form
              className="grid gap-3 border-t border-line pt-3 sm:grid-cols-[10rem_1fr_1fr_auto] sm:items-end"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                void holidaySaver.save(() =>
                  api.POST('/api/v1/calendar/holidays', {
                    body: { ...holiday, legal_entity_id: holiday.legal_entity_id || null },
                  }),
                );
              }}
            >
              <TextField
                id="hd-date"
                type="date"
                label={t('calendar.date')}
                value={holiday.date}
                error={holidaySaver.errors.date}
                onChange={(e) => setHoliday({ ...holiday, date: e.target.value })}
              />
              <TextField
                id="hd-en"
                label={t('catalogue.nameEn')}
                value={holiday.name_en}
                error={holidaySaver.errors.name_en}
                onChange={(e) => setHoliday({ ...holiday, name_en: e.target.value })}
              />
              <TextField
                id="hd-ar"
                label={t('catalogue.nameAr')}
                dir="rtl"
                value={holiday.name_ar}
                onChange={(e) => setHoliday({ ...holiday, name_ar: e.target.value })}
              />
              <Button type="submit">
                <Icon name="plus" />
                {t('calendar.addHoliday')}
              </Button>
              {(entities.data ?? []).length > 1 ? (
                <SelectField
                  id="hd-entity"
                  label={t('calendar.appliesTo')}
                  className="sm:col-span-4"
                  value={holiday.legal_entity_id}
                  options={[
                    { value: '', label: t('calendar.wholeOrganization') },
                    ...(entities.data ?? []).map((e) => ({ value: e.id, label: unitName(e, locale) })),
                  ]}
                  onChange={(e) => setHoliday({ ...holiday, legal_entity_id: e.target.value })}
                />
              ) : null}
              <div className="sm:col-span-4">
                <Failure message={holidaySaver.failure} />
              </div>
            </form>
          ) : null}
        </Section>
      </div>
    </>
  );
}
