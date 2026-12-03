/**
 * People (S1.1): the directory and the employee profile. What the server omits is simply not shown: personal fields
 * appear only for readers with the PERS class, pay only with the compensation permission and COMP (ST-AUTHZ-05).
 */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  DataGrid,
  Dialog,
  ErrorState,
  Icon,
  LoadingState,
  NoPermissionState,
  SelectField,
  TextAreaField,
  TextField,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link } from '@tanstack/react-router';
import { useState, type FormEvent, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { unitName } from '../org/structure';
import { toMinor } from '../pipeline/shared';

type Profile = Schemas['ProfileOut'];
const TYPES = ['full_time', 'part_time', 'contractor', 'intern'] as const;
const MODES = ['office', 'remote', 'hybrid'] as const;
const PERIODS = ['monthly', 'annual', 'hourly'] as const;

export function PeoplePage() {
  const { t, locale } = useI18n();
  const [q, setQ] = useState('');
  const query = $api.useQuery('get', '/api/v1/people', { params: { query: q ? { q } : {} } });
  const error: unknown = query.error;
  return (
    <>
      <header className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('people.title')}</h1>
        <TextField
          id="people-search"
          type="search"
          label={t('people.search')}
          className="w-72"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </header>
      <DataGrid
        label={t('people.title')}
        rows={query.data}
        getRowId={(p) => p.membership_id}
        status={
          query.isPending
            ? 'loading'
            : error instanceof ProblemError && error.status === 403
              ? 'forbidden'
              : query.isError
                ? 'error'
                : 'ready'
        }
        error={{ message: problemMessage(error, t('state.error.title')) }}
        onRetry={() => void query.refetch()}
        forbiddenWho={t('people.noPermission.who')}
        empty={<p>{t('people.empty')}</p>}
        columns={[
          {
            id: 'name',
            header: t('people.name'),
            cell: (p) => (
              <Link to="/people/$membershipId" params={{ membershipId: p.membership_id }} className="text-brand-text">
                <bdi className="font-medium">{p.name}</bdi>
                <span className="block text-sm text-ink-muted">
                  <bdi>{p.email}</bdi>
                </span>
              </Link>
            ),
          },
          {
            id: 'position',
            header: t('people.position'),
            cell: (p) => (p.position ? unitName(p.position, locale) : '—'),
          },
          { id: 'team', header: t('people.team'), cell: (p) => (p.unit ? <bdi>{unitName(p.unit, locale)}</bdi> : '—') },
          {
            id: 'manager',
            header: t('people.manager'),
            cell: (p) => (p.manager_name ? <bdi>{p.manager_name}</bdi> : '—'),
          },
          {
            id: 'type',
            header: t('people.employmentType'),
            cell: (p) => t(`people.type.${p.employment_type}` as MessageKey),
          },
        ]}
      />
    </>
  );
}

const route = getRouteApi('/app/people/$membershipId');

function Item({ label, children }: { label: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-sm text-ink-muted">{label}</dt>
      <dd className="text-ink">{children || <span className="text-ink-muted">{t('client.notSet')}</span>}</dd>
    </div>
  );
}

function useSave(onDone: () => void) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const save = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
      onDone();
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

function WorkDialog({ profile, onClose }: { profile: Profile; onClose: () => void }) {
  const { t, locale } = useI18n();
  const positions = $api.useQuery('get', '/api/v1/people-settings/positions');
  const seniorities = $api.useQuery('get', '/api/v1/people-settings/seniorities');
  const people = $api.useQuery('get', '/api/v1/people', { params: { query: {} } });
  const entities = $api.useQuery('get', '/api/v1/finance/legal-entities');
  const [form, setForm] = useState({
    legal_entity_id: profile.legal_entity_id ?? '',
    employee_number: profile.employee_number,
    position_id: profile.position?.id ?? '',
    seniority_id: profile.seniority?.id ?? '',
    manager_id: profile.manager?.id ?? '',
    employment_type: profile.employment_type,
    work_mode: profile.work_mode,
    start_date: profile.start_date ?? '',
    end_date: profile.end_date ?? '',
    capacity_percent: String(profile.capacity_percent),
    work_phone: profile.work_phone,
  });
  const { save, failure, errors } = useSave(onClose);
  const set = (name: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [name]: e.target.value });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save(() =>
      api.PATCH('/api/v1/people/{membership_id}', {
        params: { path: { membership_id: profile.membership_id }, header: { 'If-Match': `"${profile.version}"` } },
        body: {
          employee_number: form.employee_number,
          position_id: form.position_id || null,
          seniority_id: form.seniority_id || null,
          manager_id: form.manager_id || null,
          employment_type: form.employment_type as (typeof TYPES)[number],
          work_mode: form.work_mode as (typeof MODES)[number],
          start_date: form.start_date || null,
          end_date: form.end_date || null,
          capacity_percent: Number(form.capacity_percent),
          work_phone: form.work_phone,
          legal_entity_id: form.legal_entity_id || null,
        },
      }),
    );
  };
  const named = (rows: { id: string; name_en: string; name_ar: string; archived: boolean }[] | undefined) => [
    { value: '', label: '—' },
    ...(rows ?? []).filter((r) => !r.archived).map((r) => ({ value: r.id, label: unitName(r, locale) })),
  ];
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('people.editWork')}>
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <TextField
          id="p-number"
          label={t('people.employeeNumber')}
          value={form.employee_number}
          error={errors.employee_number}
          onChange={set('employee_number')}
        />
        <SelectField
          id="p-position"
          label={t('people.position')}
          value={form.position_id}
          options={named(positions.data)}
          error={errors.position_id}
          onChange={set('position_id')}
        />
        <SelectField
          id="p-seniority"
          label={t('people.seniority')}
          value={form.seniority_id}
          options={named(seniorities.data)}
          onChange={set('seniority_id')}
        />
        <SelectField
          id="p-manager"
          label={t('people.manager')}
          value={form.manager_id}
          error={errors.manager_id}
          options={[
            { value: '', label: '—' },
            ...(people.data ?? [])
              .filter((p) => p.membership_id !== profile.membership_id)
              .map((p) => ({ value: p.membership_id, label: p.name })),
          ]}
          onChange={set('manager_id')}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="p-type"
            label={t('people.employmentType')}
            value={form.employment_type}
            options={TYPES.map((v) => ({ value: v, label: t(`people.type.${v}` as MessageKey) }))}
            onChange={set('employment_type')}
          />
          <SelectField
            id="p-mode"
            label={t('people.workMode')}
            value={form.work_mode}
            options={MODES.map((v) => ({ value: v, label: t(`people.mode.${v}` as MessageKey) }))}
            onChange={set('work_mode')}
          />
          <TextField
            id="p-start"
            type="date"
            label={t('people.startDate')}
            value={form.start_date}
            onChange={set('start_date')}
          />
          <TextField
            id="p-end"
            type="date"
            label={t('people.endDate')}
            value={form.end_date}
            error={errors.end_date}
            onChange={set('end_date')}
          />
          <TextField
            id="p-capacity"
            inputMode="numeric"
            label={t('people.capacity')}
            value={form.capacity_percent}
            error={errors.capacity_percent}
            onChange={set('capacity_percent')}
          />
          <TextField id="p-phone" label={t('people.workPhone')} value={form.work_phone} onChange={set('work_phone')} />
          {(entities.data ?? []).length > 0 ? (
            <SelectField
              id="p-entity"
              label={t('people.legalEntity')}
              value={form.legal_entity_id}
              options={[
                { value: '', label: t('people.defaultEntity') },
                ...(entities.data ?? []).map((e) => ({ value: e.id, label: unitName(e, locale) })),
              ]}
              onChange={set('legal_entity_id')}
            />
          ) : null}
        </div>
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

function PersonalDialog({ profile, onClose }: { profile: Profile; onClose: () => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({
    birth_date: profile.birth_date ?? '',
    personal_email: profile.personal_email ?? '',
    personal_phone: profile.personal_phone ?? '',
    address: profile.address ?? '',
    emergency_contact_name: profile.emergency_contact_name ?? '',
    emergency_contact_phone: profile.emergency_contact_phone ?? '',
    national_id: profile.national_id ?? '',
    passport_number: profile.passport_number ?? '',
  });
  const { save, failure, errors } = useSave(onClose);
  const set = (name: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [name]: e.target.value });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save(() =>
      api.PATCH('/api/v1/people/{membership_id}', {
        params: { path: { membership_id: profile.membership_id }, header: { 'If-Match': `"${profile.version}"` } },
        body: { ...form, birth_date: form.birth_date || null },
      }),
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('people.editPersonal')}
      description={t('people.personalHelp')}
    >
      <form onSubmit={submit} className="flex flex-col gap-4" noValidate>
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="pp-birth"
            type="date"
            label={t('people.birthDate')}
            value={form.birth_date}
            error={errors.birth_date}
            onChange={set('birth_date')}
          />
          <TextField
            id="pp-email"
            type="email"
            label={t('people.personalEmail')}
            value={form.personal_email}
            error={errors.personal_email}
            onChange={set('personal_email')}
          />
          <TextField
            id="pp-phone"
            label={t('people.personalPhone')}
            value={form.personal_phone}
            onChange={set('personal_phone')}
          />
          <TextField
            id="pp-national"
            label={t('people.nationalId')}
            value={form.national_id}
            autoComplete="off"
            error={errors.national_id}
            onChange={set('national_id')}
          />
          <TextField
            id="pp-passport"
            label={t('people.passport')}
            value={form.passport_number}
            autoComplete="off"
            error={errors.passport_number}
            onChange={set('passport_number')}
          />
          <TextField
            id="pp-emergency-name"
            label={t('people.emergencyName')}
            value={form.emergency_contact_name}
            onChange={set('emergency_contact_name')}
          />
          <TextField
            id="pp-emergency-phone"
            label={t('people.emergencyPhone')}
            value={form.emergency_contact_phone}
            onChange={set('emergency_contact_phone')}
          />
        </div>
        <TextAreaField id="pp-address" label={t('people.address')} value={form.address} onChange={set('address')} />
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

function SkillsDialog({ profile, onClose }: { profile: Profile; onClose: () => void }) {
  const { t, locale } = useI18n();
  const skills = $api.useQuery('get', '/api/v1/people-settings/skills');
  const [levels, setLevels] = useState<Record<string, string>>(
    Object.fromEntries(profile.skills.map((s) => [s.skill_id, String(s.level)])),
  );
  const { save, failure } = useSave(onClose);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    void save(() =>
      api.PUT('/api/v1/people/{membership_id}/skills', {
        params: { path: { membership_id: profile.membership_id } },
        body: {
          skills: Object.entries(levels)
            .filter(([, v]) => v)
            .map(([skill_id, v]) => ({ skill_id, level: Number(v) })),
        },
      }),
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('people.assessSkills')}
      description={t('people.skillsHelp')}
    >
      <form onSubmit={submit} className="flex flex-col gap-3" noValidate>
        {(skills.data ?? [])
          .filter((s) => !s.archived)
          .map((s) => (
            <SelectField
              key={s.id}
              id={`skill-${s.id}`}
              label={unitName(s, locale)}
              value={levels[s.id] ?? ''}
              options={[
                { value: '', label: t('people.skillUnknown') },
                ...[1, 2, 3, 4, 5].map((n) => ({ value: String(n), label: t(`people.level.${n}` as MessageKey) })),
              ]}
              onChange={(e) => setLevels({ ...levels, [s.id]: e.target.value })}
            />
          ))}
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

function Capacity({ membershipId }: { membershipId: string }) {
  const { t, number } = useI18n();
  // The viewer's current month, so the figure follows the page's clock (and stays stable in tests).
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  const first = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-01`;
  const lastDay = new Date(now.getFullYear(), now.getMonth() + 1, 0).getDate();
  const last = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(lastDay)}`;
  const query = $api.useQuery('get', '/api/v1/people/{membership_id}/capacity', {
    params: { path: { membership_id: membershipId }, query: { from: first, to: last } },
  });
  if (!query.data) return null;
  return (
    <p className="text-ink-secondary">
      {t('people.capacityThisMonth', { hours: number(query.data.minutes / 60, { maximumFractionDigits: 1 }) })}
    </p>
  );
}

function Compensation({ membershipId }: { membershipId: string }) {
  const { t, money, date } = useI18n();
  const query = $api.useQuery(
    'get',
    '/api/v1/people/{membership_id}/compensation',
    { params: { path: { membership_id: membershipId } } },
    { retry: false },
  );
  const [adding, setAdding] = useState(false);
  const [form, setForm] = useState({ amount: '', currency: 'EGP', period: 'monthly', effective_from: '', reason: '' });
  const { save, failure, errors } = useSave(() => setAdding(false));
  if ((query.error as unknown) instanceof ProblemError) return null; // no pay access: the section does not exist
  return (
    <section aria-labelledby="pay" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="pay" className="text-heading-sm font-semibold">
          {t('people.pay')}
        </h2>
        <Button onClick={() => setAdding(true)}>
          <Icon name="plus" />
          {t('people.payAdd')}
        </Button>
      </div>
      <p className="text-sm text-ink-muted">{t('people.payHelp')}</p>
      {(query.data ?? []).length === 0 ? (
        <p className="text-ink-muted">{t('people.payEmpty')}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {(query.data ?? []).map((p) => (
            <li key={p.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span>
                {date(p.effective_from)}
                {p.reason ? ` · ${p.reason}` : ''}
              </span>
              <span className="ns-tabular">
                {money(p.amount_minor, p.currency)} · {t(`people.period.${p.period}` as MessageKey)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {adding ? (
        <Dialog open onOpenChange={(open) => !open && setAdding(false)} title={t('people.payAdd')}>
          <form
            className="flex flex-col gap-4"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              void save(() =>
                api.POST('/api/v1/people/{membership_id}/compensation', {
                  params: { path: { membership_id: membershipId } },
                  body: {
                    amount_minor: toMinor(form.amount, form.currency) ?? -1,
                    currency: form.currency,
                    period: form.period as (typeof PERIODS)[number],
                    effective_from: form.effective_from,
                    reason: form.reason,
                  },
                }),
              );
            }}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField
                id="pay-amount"
                inputMode="decimal"
                label={t('people.payAmount')}
                value={form.amount}
                error={errors.amount_minor}
                onChange={(e) => setForm({ ...form, amount: e.target.value })}
              />
              <TextField
                id="pay-currency"
                label={t('opportunity.field.currency')}
                value={form.currency}
                maxLength={3}
                onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })}
              />
              <SelectField
                id="pay-period"
                label={t('people.payPeriod')}
                value={form.period}
                options={PERIODS.map((p) => ({ value: p, label: t(`people.period.${p}` as MessageKey) }))}
                onChange={(e) => setForm({ ...form, period: e.target.value })}
              />
              <TextField
                id="pay-from"
                type="date"
                label={t('people.payFrom')}
                value={form.effective_from}
                error={errors.effective_from}
                onChange={(e) => setForm({ ...form, effective_from: e.target.value })}
              />
            </div>
            <TextField
              id="pay-reason"
              label={t('people.payReason')}
              value={form.reason}
              onChange={(e) => setForm({ ...form, reason: e.target.value })}
            />
            <Failure message={failure} />
            <div className="flex justify-end gap-2">
              <Button onClick={() => setAdding(false)}>{t('common.cancel')}</Button>
              <Button variant="primary" type="submit">
                {t('common.save')}
              </Button>
            </div>
          </form>
        </Dialog>
      ) : null}
    </section>
  );
}

export function PersonPage() {
  const { t, locale, date, number } = useI18n();
  const { can } = useAuth();
  const { membershipId } = route.useParams();
  const [dialog, setDialog] = useState<'work' | 'personal' | 'skills' | null>(null);
  const query = $api.useQuery('get', '/api/v1/people/{membership_id}', {
    params: { path: { membership_id: membershipId } },
  });
  const back = (
    <Link to="/people" className="mb-4 inline-flex items-center gap-2 text-brand-text">
      <Icon name="back" />
      {t('people.title')}
    </Link>
  );
  const error: unknown = query.error;
  if (query.isPending)
    return (
      <>
        {back}
        <LoadingState />
      </>
    );
  if (error instanceof ProblemError && (error.status === 403 || error.status === 404))
    return (
      <>
        {back}
        <NoPermissionState whoCanGrant={t('people.noPermission.who')} />
      </>
    );
  if (query.isError || !query.data)
    return (
      <>
        {back}
        <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void query.refetch()} />
      </>
    );
  const p = query.data;
  return (
    <>
      {back}
      <header className="mb-6 flex flex-col gap-1">
        <h1 className="text-heading-lg font-semibold">
          <bdi>{p.name}</bdi>
        </h1>
        <p className="text-ink-secondary">
          {[
            p.position ? unitName(p.position, locale) : '',
            p.seniority ? unitName(p.seniority, locale) : '',
            p.unit ? unitName(p.unit, locale) : '',
          ]
            .filter(Boolean)
            .join(' · ') || <bdi>{p.email}</bdi>}
        </p>
      </header>
      <div className="flex flex-col gap-6">
        <section aria-labelledby="work" className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="work" className="text-heading-sm font-semibold">
              {t('people.work')}
            </h2>
            {p.can_edit ? (
              <Button onClick={() => setDialog('work')}>
                <Icon name="edit" />
                {t('client.edit')}
              </Button>
            ) : null}
          </div>
          <dl className="grid gap-4 sm:grid-cols-3">
            <Item label={t('people.email')}>
              <bdi>{p.email}</bdi>
            </Item>
            <Item label={t('people.employeeNumber')}>
              {p.employee_number ? <bdi className="ns-code">{p.employee_number}</bdi> : null}
            </Item>
            <Item label={t('people.manager')}>{p.manager ? <bdi>{p.manager.name}</bdi> : null}</Item>
            <Item label={t('people.employmentType')}>{t(`people.type.${p.employment_type}` as MessageKey)}</Item>
            <Item label={t('people.workMode')}>{t(`people.mode.${p.work_mode}` as MessageKey)}</Item>
            <Item label={t('people.capacity')}>
              <span className="ns-tabular">{number(p.capacity_percent / 100, { style: 'percent' })}</span>
            </Item>
            <Item label={t('people.startDate')}>{p.start_date ? date(p.start_date) : null}</Item>
            <Item label={t('people.endDate')}>{p.end_date ? date(p.end_date) : null}</Item>
            <Item label={t('people.workPhone')}>{p.work_phone ? <bdi>{p.work_phone}</bdi> : null}</Item>
          </dl>
          <Capacity membershipId={p.membership_id} />
        </section>
        <section aria-labelledby="skills" className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="skills" className="text-heading-sm font-semibold">
              {t('people.skills')}
            </h2>
            {p.can_assess ? (
              <Button onClick={() => setDialog('skills')}>
                <Icon name="edit" />
                {t('people.assessSkills')}
              </Button>
            ) : null}
          </div>
          {p.skills.length === 0 ? (
            <p className="text-ink-muted">{t('people.noSkills')}</p>
          ) : (
            <ul className="flex flex-wrap gap-2">
              {p.skills.map((s) => (
                <li key={s.skill_id} className="rounded-md border border-line px-3 py-1">
                  <bdi>{unitName(s, locale)}</bdi> · {t(`people.level.${s.level}` as MessageKey)}
                </li>
              ))}
            </ul>
          )}
        </section>
        {p.personal_visible ? (
          <section
            aria-labelledby="personal"
            className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 id="personal" className="text-heading-sm font-semibold">
                {t('people.personal')}
              </h2>
              {p.can_edit ? (
                <Button onClick={() => setDialog('personal')}>
                  <Icon name="edit" />
                  {t('client.edit')}
                </Button>
              ) : null}
            </div>
            <dl className="grid gap-4 sm:grid-cols-3">
              <Item label={t('people.birthDate')}>{p.birth_date ? date(p.birth_date) : null}</Item>
              <Item label={t('people.personalEmail')}>{p.personal_email ? <bdi>{p.personal_email}</bdi> : null}</Item>
              <Item label={t('people.personalPhone')}>{p.personal_phone ? <bdi>{p.personal_phone}</bdi> : null}</Item>
              <Item label={t('people.nationalId')}>
                {p.national_id ? <bdi className="ns-code">{p.national_id}</bdi> : null}
              </Item>
              <Item label={t('people.passport')}>
                {p.passport_number ? <bdi className="ns-code">{p.passport_number}</bdi> : null}
              </Item>
              <Item label={t('people.emergencyName')}>
                {p.emergency_contact_name ? <bdi>{p.emergency_contact_name}</bdi> : null}
              </Item>
              <Item label={t('people.emergencyPhone')}>
                {p.emergency_contact_phone ? <bdi>{p.emergency_contact_phone}</bdi> : null}
              </Item>
              <Item label={t('people.address')}>
                {p.address ? <bdi className="whitespace-pre-line">{p.address}</bdi> : null}
              </Item>
            </dl>
          </section>
        ) : null}
        {can('people.compensation:read') ? <Compensation membershipId={p.membership_id} /> : null}
      </div>
      {dialog === 'work' ? <WorkDialog key={p.version} profile={p} onClose={() => setDialog(null)} /> : null}
      {dialog === 'personal' ? <PersonalDialog key={p.version} profile={p} onClose={() => setDialog(null)} /> : null}
      {dialog === 'skills' ? <SkillsDialog profile={p} onClose={() => setDialog(null)} /> : null}
    </>
  );
}
