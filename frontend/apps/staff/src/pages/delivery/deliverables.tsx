/**
 * Deliverables (S1.5a): the brief (the type's fields, D-7), versions with their review history, and submitting a
 * version for internal review (D-6), which happens in the approvals inbox. A review that asks for changes opens the
 * next version.
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, EmptyState, Icon, SelectField, TextAreaField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { ClientSection } from './client';
import { DeliverableStatus, ifMatch, RecordState, type Deliverable, type Project } from './shared';

type FieldSpec = Schemas['FieldSpecSchema'];
type Values = Record<string, string>;

function label(spec: FieldSpec, locale: string) {
  return (locale === 'ar' ? spec.label_ar || spec.label_en : spec.label_en || spec.label_ar) || spec.key;
}

export function typeName(row: { name_en: string; name_ar: string }, locale: string) {
  return locale === 'ar' ? row.name_ar || row.name_en : row.name_en || row.name_ar;
}

function asText(value: unknown): string {
  return value === null || value === undefined ? '' : String(value as string | number);
}

/** One input per field of the deliverable type; required ones are marked (D-7). */
function BriefFields({
  fields,
  values,
  onChange,
  errors,
  disabled = false,
  idPrefix,
}: {
  fields: FieldSpec[];
  values: Values;
  onChange: (values: Values) => void;
  errors: Record<string, string>;
  disabled?: boolean;
  idPrefix: string;
}) {
  const { t, locale } = useI18n();
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {fields.map((spec) => {
        const common = {
          id: `${idPrefix}-${spec.key}`,
          label: label(spec, locale),
          value: values[spec.key] ?? '',
          required: spec.required ?? false,
          disabled,
          error: errors[`values.${spec.key}`],
        };
        const set = (value: string) => onChange({ ...values, [spec.key]: value });
        if (spec.kind === 'long_text')
          return (
            <TextAreaField key={spec.key} {...common} className="sm:col-span-2" onChange={(e) => set(e.target.value)} />
          );
        if (spec.kind === 'choice')
          return (
            <SelectField
              key={spec.key}
              {...common}
              options={[
                { value: '', label: t('deliverables.choose') },
                ...(spec.choices ?? []).map((c) => ({ value: c, label: c })),
              ]}
              onChange={(e) => set(e.target.value)}
            />
          );
        return (
          <TextField
            key={spec.key}
            {...common}
            type={spec.kind === 'date' ? 'date' : spec.kind === 'url' ? 'url' : 'text'}
            inputMode={spec.kind === 'number' ? 'decimal' : undefined}
            onChange={(e) => set(e.target.value)}
          />
        );
      })}
    </div>
  );
}

function NewDeliverableDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const types = $api.useQuery('get', '/api/v1/deliverable-types');
  const tasks = $api.useQuery('get', '/api/v1/tasks', { params: { query: { 'filter[project_id]': project.id } } });
  const usable = (types.data ?? []).filter((x) => !x.archived);
  const [form, setForm] = useState({ type_id: '', title: '', task_id: '', contributor_id: '' });
  const [values, setValues] = useState<Values>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const typeId = form.type_id || usable[0]?.id || '';
  const chosen = usable.find((x) => x.id === typeId);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      const { data } = await api.POST('/api/v1/projects/{project_id}/deliverables', {
        params: { path: { project_id: project.id } },
        body: {
          deliverable_type_id: typeId,
          title: form.title,
          values,
          ...(form.task_id ? { task_id: form.task_id } : {}),
          ...(form.contributor_id ? { contributor_id: form.contributor_id } : {}),
        },
      });
      await queryClient.invalidateQueries();
      onClose();
      if (data) void navigate({ to: '/deliverables/$deliverableId', params: { deliverableId: data.id } });
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('deliverables.new')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="deliverable-type"
            label={t('deliverables.type')}
            value={typeId}
            error={errors.deliverable_type_id}
            options={usable.map((x) => ({ value: x.id, label: typeName(x, locale) }))}
            onChange={(e) => {
              setForm({ ...form, type_id: e.target.value });
              setValues({});
            }}
          />
          <TextField
            id="deliverable-title"
            label={t('deliverables.titleField')}
            value={form.title}
            error={errors.title}
            onChange={(e) => setForm({ ...form, title: e.target.value })}
            required
          />
          <SelectField
            id="deliverable-task"
            label={t('deliverables.task')}
            value={form.task_id}
            error={errors.task_id}
            options={[
              { value: '', label: t('deliverables.noTask') },
              ...(tasks.data ?? []).map((x) => ({ value: x.id, label: x.title })),
            ]}
            onChange={(e) => setForm({ ...form, task_id: e.target.value })}
          />
          {project.can_manage ? (
            <SelectField
              id="deliverable-contributor"
              label={t('deliverables.contributor')}
              value={form.contributor_id}
              error={errors.contributor_id}
              options={[
                { value: '', label: t('deliverables.me') },
                ...project.members.map((m) => ({ value: m.membership_id, label: m.name })),
              ]}
              onChange={(e) => setForm({ ...form, contributor_id: e.target.value })}
            />
          ) : null}
        </div>
        {chosen?.fields.length ? (
          <fieldset className="flex flex-col gap-3 rounded-md border border-line p-4">
            <legend className="px-1 font-semibold">{t('deliverables.brief')}</legend>
            <BriefFields
              fields={chosen.fields}
              values={values}
              onChange={setValues}
              errors={errors}
              idPrefix="new-brief"
            />
          </fieldset>
        ) : null}
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit" disabled={!typeId}>
            {t('deliverables.create')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function DeliverablesSection({ project }: { project: Project }) {
  const { t, locale } = useI18n();
  const [creating, setCreating] = useState(false);
  const query = $api.useQuery('get', '/api/v1/deliverables', {
    params: { query: { 'filter[project_id]': project.id } },
  });
  const open = project.status !== 'closed' && project.status !== 'cancelled';
  return (
    <section aria-labelledby="project-deliverables" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="project-deliverables" className="text-heading-sm font-semibold">
          {t('deliverables.title')}
        </h2>
        {open ? (
          <Button onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('deliverables.new')}
          </Button>
        ) : null}
      </div>
      {(query.data ?? []).length === 0 ? (
        <EmptyState title={t('deliverables.empty')} body={t('deliverables.emptyBody')} />
      ) : (
        <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
          {(query.data ?? []).map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
              <span className="flex flex-col">
                <Link
                  to="/deliverables/$deliverableId"
                  params={{ deliverableId: d.id }}
                  className="font-medium text-brand-text"
                >
                  <bdi>{d.title}</bdi>
                </Link>
                <span className="text-sm text-ink-muted">
                  <bdi>{typeName({ name_en: d.type_name_en, name_ar: d.type_name_ar }, locale)}</bdi> ·{' '}
                  <bdi>{d.contributor_name}</bdi> · {t('deliverables.version', { n: d.current_version })}
                </span>
              </span>
              <DeliverableStatus status={d.status} />
            </li>
          ))}
        </ul>
      )}
      {creating ? <NewDeliverableDialog project={project} onClose={() => setCreating(false)} /> : null}
    </section>
  );
}

function SubmitPanel({ deliverable }: { deliverable: Deliverable }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState({ link: '', note: '' });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await api.POST('/api/v1/deliverables/{deliverable_id}/submit', {
        params: { path: { deliverable_id: deliverable.id }, header: ifMatch(deliverable.lock) },
        body: form,
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      const found = fieldErrors(error, t);
      setErrors(found);
      setFailure(
        Object.keys(found).some((k) => k.startsWith('values.'))
          ? t('deliverables.fillBrief')
          : problemMessage(error, t('state.error.title')),
      );
    }
  };
  return (
    <form
      onSubmit={(e) => void submit(e)}
      className="flex flex-col gap-3 rounded-lg border border-line bg-surface p-4"
      noValidate
      aria-labelledby="submit-version"
    >
      <h2 id="submit-version" className="text-heading-sm font-semibold">
        {t('deliverables.submitVersion', { n: deliverable.current_version })}
      </h2>
      <TextField
        id="version-link"
        type="url"
        label={t('deliverables.link')}
        hint={t('deliverables.linkHint')}
        value={form.link}
        error={errors.file_id ?? errors.link}
        onChange={(e) => setForm({ ...form, link: e.target.value })}
      />
      <TextAreaField
        id="version-note"
        label={t('deliverables.note')}
        value={form.note}
        onChange={(e) => setForm({ ...form, note: e.target.value })}
      />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <Button variant="primary" type="submit" className="self-end">
        {t('deliverables.submit')}
      </Button>
    </form>
  );
}

function BriefEditor({ deliverable }: { deliverable: Deliverable }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Values>(() =>
    Object.fromEntries(Object.entries(deliverable.values).map(([k, v]) => [k, asText(v)])),
  );
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      const changed = Object.fromEntries(deliverable.fields.map((f) => [f.key, values[f.key] ?? '']));
      await api.PATCH('/api/v1/deliverables/{deliverable_id}', {
        params: { path: { deliverable_id: deliverable.id }, header: ifMatch(deliverable.lock) },
        body: { values: changed },
      });
      setErrors({});
      await queryClient.invalidateQueries();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  if (!deliverable.fields.length) return null;
  return (
    <form onSubmit={(e) => void save(e)} className="flex flex-col gap-3" noValidate aria-labelledby="brief-heading">
      <h2 id="brief-heading" className="text-heading-sm font-semibold">
        {t('deliverables.brief')}
      </h2>
      <BriefFields
        fields={deliverable.fields}
        values={values}
        onChange={setValues}
        errors={errors}
        disabled={!deliverable.can_edit}
        idPrefix="brief"
      />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {deliverable.can_edit ? (
        <Button type="submit" className="self-end">
          {t('common.save')}
        </Button>
      ) : null}
    </form>
  );
}

const route = getRouteApi('/app/deliverables/$deliverableId');

export function DeliverablePage() {
  const { t, locale, date } = useI18n();
  const { deliverableId } = route.useParams();
  const query = $api.useQuery('get', '/api/v1/deliverables/{deliverable_id}', {
    params: { path: { deliverable_id: deliverableId } },
  });
  const d = query.data;
  return (
    <RecordState query={query}>
      {d ? (
        <div className="flex flex-col gap-6">
          <header className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              <Link to="/projects/$projectId" params={{ projectId: d.project_id }} className="text-sm text-brand-text">
                <bdi>{d.project_name}</bdi>
              </Link>
              <h1 className="text-heading-lg font-semibold">
                <bdi>{d.title}</bdi>
              </h1>
              <p className="text-ink-secondary">
                <bdi>{typeName({ name_en: d.type_name_en, name_ar: d.type_name_ar }, locale)}</bdi> ·{' '}
                <bdi>{d.contributor_name}</bdi> · {t('deliverables.version', { n: d.current_version })}
              </p>
            </div>
            <DeliverableStatus status={d.status} />
          </header>
          {d.can_review ? (
            <p role="status" className="rounded-md border border-line bg-subtle p-3">
              {t('deliverables.reviewInInbox')}{' '}
              <Link to="/approvals" className="font-medium text-brand-text underline">
                {t('shell.nav.approvals')}
              </Link>
            </p>
          ) : null}
          <BriefEditor key={d.lock} deliverable={d} />
          {d.can_edit ? <SubmitPanel key={`submit-${d.lock}`} deliverable={d} /> : null}
          <section aria-labelledby="versions-heading" className="flex flex-col gap-2">
            <h2 id="versions-heading" className="text-heading-sm font-semibold">
              {t('deliverables.versions')}
            </h2>
            <ol className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
              {d.versions.map((v) => (
                <li key={v.number} className="flex flex-col gap-1 py-3">
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-medium">{t('deliverables.version', { n: v.number })}</span>
                    {v.decision ? (
                      <span className="text-sm">{t(`deliverables.decision.${v.decision}` as MessageKey)}</span>
                    ) : v.submitted_at ? (
                      <span className="text-sm text-ink-muted">{t('deliverables.decision.pending')}</span>
                    ) : (
                      <span className="text-sm text-ink-muted">{t('deliverables.notSubmitted')}</span>
                    )}
                  </span>
                  {v.submitted_at ? (
                    <span className="text-sm text-ink-secondary">
                      {t('deliverables.submittedBy', { name: v.submitted_by, date: date(v.submitted_at) })}
                    </span>
                  ) : null}
                  {v.link ? (
                    <a href={v.link} target="_blank" rel="noreferrer noopener" className="text-brand-text underline">
                      <bdi>{v.link}</bdi>
                    </a>
                  ) : null}
                  {v.note ? (
                    <p className="text-sm">
                      <bdi>{v.note}</bdi>
                    </p>
                  ) : null}
                  {v.review_comment ? (
                    <p className="text-sm text-ink-secondary">
                      <bdi>{v.reviewer}</bdi>: <bdi>{v.review_comment}</bdi>
                    </p>
                  ) : null}
                </li>
              ))}
            </ol>
          </section>
          <ClientSection deliverable={d} />
        </div>
      ) : null}
    </RecordState>
  );
}
