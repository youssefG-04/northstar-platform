/**
 * Delivery settings (S1.5a): project templates (phases with dated tasks by role, and milestones; L-11 projects start
 * from them) and deliverable types (the brief's fields, D-7).
 */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, EmptyState, Icon, SelectField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { typeName } from '../delivery/deliverables';

type Template = Schemas['ProjectTemplateOut'];
type DeliverableType = Schemas['DeliverableTypeOut'];
type FieldSpec = Schemas['FieldSpecSchema'];

const KINDS = ['text', 'long_text', 'date', 'number', 'url', 'choice'] as const;

function useSubmit(onDone: () => void) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const run = async (action: () => Promise<unknown>) => {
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
  return { run, errors, failure };
}

interface TaskDraft {
  title_en: string;
  title_ar: string;
  offset_days: string;
  duration_days: string;
  hours: string;
  job_role_id: string;
}
interface PhaseDraft {
  name_en: string;
  name_ar: string;
  tasks: TaskDraft[];
}

const emptyTask = (): TaskDraft => ({
  title_en: '',
  title_ar: '',
  offset_days: '0',
  duration_days: '1',
  hours: '',
  job_role_id: '',
});

function TemplateDialog({ template, onClose }: { template: Template | null; onClose: () => void }) {
  const { t, locale } = useI18n();
  const { can } = useAuth();
  const roles = $api.useQuery('get', '/api/v1/commercial/job-roles', {}, { enabled: can('catalogue:read') });
  const { run, errors, failure } = useSubmit(onClose);
  const [names, setNames] = useState({ name_en: template?.name_en ?? '', name_ar: template?.name_ar ?? '' });
  const [phases, setPhases] = useState<PhaseDraft[]>(
    () =>
      template?.phases.map((p) => ({
        name_en: p.name_en ?? '',
        name_ar: p.name_ar ?? '',
        tasks: (p.tasks ?? []).map((x) => ({
          title_en: x.title_en ?? '',
          title_ar: x.title_ar ?? '',
          offset_days: String(x.offset_days ?? 0),
          duration_days: String(x.duration_days ?? 1),
          hours: x.estimate_minutes ? String(x.estimate_minutes / 60) : '',
          job_role_id: x.job_role_id ?? '',
        })),
      })) ?? [{ name_en: '', name_ar: '', tasks: [emptyTask()] }],
  );
  const [milestones, setMilestones] = useState(
    () =>
      template?.milestones.map((m) => ({
        title_en: m.title_en ?? '',
        title_ar: m.title_ar ?? '',
        offset_days: String(m.offset_days ?? 0),
      })) ?? [],
  );
  const roleOptions = [
    { value: '', label: t('templates.anyRole') },
    ...(roles.data ?? [])
      .filter((r) => !r.archived)
      .map((r) => ({ value: r.id, label: locale === 'ar' ? r.name_ar || r.name_en : r.name_en })),
  ];
  const setPhase = (i: number, phase: PhaseDraft) => setPhases(phases.map((p, j) => (j === i ? phase : p)));
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const body = {
      ...names,
      phases: phases.map((p) => ({
        name_en: p.name_en,
        name_ar: p.name_ar,
        tasks: p.tasks.map((x) => ({
          title_en: x.title_en,
          title_ar: x.title_ar,
          offset_days: Number(x.offset_days || 0),
          duration_days: Number(x.duration_days || 1),
          estimate_minutes: Math.round(Number(x.hours || 0) * 60),
          job_role_id: x.job_role_id || null,
        })),
      })),
      milestones: milestones.map((m) => ({ ...m, offset_days: Number(m.offset_days || 0) })),
    };
    await run(() =>
      template
        ? api.PUT('/api/v1/project-templates/{template_id}', {
            params: { path: { template_id: template.id } },
            body,
          })
        : api.POST('/api/v1/project-templates', { body }),
    );
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t(template ? 'templates.edit' : 'templates.new')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="template-name-en"
            label={t('templates.nameEn')}
            value={names.name_en}
            error={errors.name_en}
            onChange={(e) => setNames({ ...names, name_en: e.target.value })}
          />
          <TextField
            id="template-name-ar"
            dir="rtl"
            label={t('templates.nameAr')}
            value={names.name_ar}
            onChange={(e) => setNames({ ...names, name_ar: e.target.value })}
          />
        </div>
        {phases.map((phase, i) => (
          <fieldset key={i} className="flex flex-col gap-3 rounded-md border border-line p-3">
            <legend className="px-1 font-semibold">{t('templates.phase', { n: i + 1 })}</legend>
            <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
              <TextField
                id={`phase-${i}-name`}
                label={t('templates.phaseName')}
                value={phase.name_en}
                error={errors[`phases[${i}].name_en`]}
                onChange={(e) => setPhase(i, { ...phase, name_en: e.target.value })}
              />
              <TextField
                id={`phase-${i}-name-ar`}
                dir="rtl"
                label={t('templates.phaseNameAr')}
                value={phase.name_ar}
                onChange={(e) => setPhase(i, { ...phase, name_ar: e.target.value })}
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('templates.removePhase', { n: i + 1 })}
                onClick={() => setPhases(phases.filter((_, j) => j !== i))}
              >
                <Icon name="close" />
              </Button>
            </div>
            <ol className="flex flex-col gap-2">
              {phase.tasks.map((task, k) => {
                const setTask = (next: TaskDraft) =>
                  setPhase(i, { ...phase, tasks: phase.tasks.map((x, m) => (m === k ? next : x)) });
                return (
                  <li key={k} className="grid gap-2 sm:grid-cols-[2fr_5rem_5rem_5rem_1fr_auto]">
                    <TextField
                      id={`phase-${i}-task-${k}-title`}
                      label={t('templates.task')}
                      value={task.title_en}
                      error={errors[`phases[${i}].tasks[${k}].title_en`] ?? errors[`phases[${i}].tasks[${k}]`]}
                      onChange={(e) => setTask({ ...task, title_en: e.target.value })}
                    />
                    <TextField
                      id={`phase-${i}-task-${k}-offset`}
                      inputMode="numeric"
                      label={t('templates.startDay')}
                      value={task.offset_days}
                      onChange={(e) => setTask({ ...task, offset_days: e.target.value })}
                    />
                    <TextField
                      id={`phase-${i}-task-${k}-duration`}
                      inputMode="numeric"
                      label={t('templates.days')}
                      value={task.duration_days}
                      onChange={(e) => setTask({ ...task, duration_days: e.target.value })}
                    />
                    <TextField
                      id={`phase-${i}-task-${k}-hours`}
                      inputMode="decimal"
                      label={t('templates.hours')}
                      value={task.hours}
                      onChange={(e) => setTask({ ...task, hours: e.target.value })}
                    />
                    <SelectField
                      id={`phase-${i}-task-${k}-role`}
                      label={t('templates.role')}
                      value={task.job_role_id}
                      options={roleOptions}
                      onChange={(e) => setTask({ ...task, job_role_id: e.target.value })}
                    />
                    <Button
                      variant="ghost"
                      compact
                      className="self-end"
                      aria-label={t('templates.removeTask', { title: task.title_en })}
                      onClick={() => setPhase(i, { ...phase, tasks: phase.tasks.filter((_, m) => m !== k) })}
                    >
                      <Icon name="close" />
                    </Button>
                  </li>
                );
              })}
            </ol>
            <Button
              compact
              className="self-start"
              onClick={() => setPhase(i, { ...phase, tasks: [...phase.tasks, emptyTask()] })}
            >
              <Icon name="plus" />
              {t('templates.addTask')}
            </Button>
          </fieldset>
        ))}
        <Button
          className="self-start"
          onClick={() => setPhases([...phases, { name_en: '', name_ar: '', tasks: [emptyTask()] }])}
        >
          <Icon name="plus" />
          {t('templates.addPhase')}
        </Button>
        <fieldset className="flex flex-col gap-2 rounded-md border border-line p-3">
          <legend className="px-1 font-semibold">{t('projects.milestones')}</legend>
          {milestones.map((m, i) => (
            <div key={i} className="grid gap-2 sm:grid-cols-[2fr_6rem_auto]">
              <TextField
                id={`milestone-${i}-title`}
                label={t('templates.milestone')}
                value={m.title_en}
                error={errors[`milestones[${i}].title_en`]}
                onChange={(e) =>
                  setMilestones(milestones.map((x, j) => (j === i ? { ...x, title_en: e.target.value } : x)))
                }
              />
              <TextField
                id={`milestone-${i}-offset`}
                inputMode="numeric"
                label={t('templates.dueDay')}
                value={m.offset_days}
                onChange={(e) =>
                  setMilestones(milestones.map((x, j) => (j === i ? { ...x, offset_days: e.target.value } : x)))
                }
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('templates.removeMilestone', { title: m.title_en })}
                onClick={() => setMilestones(milestones.filter((_, j) => j !== i))}
              >
                <Icon name="close" />
              </Button>
            </div>
          ))}
          <Button
            compact
            className="self-start"
            onClick={() => setMilestones([...milestones, { title_en: '', title_ar: '', offset_days: '0' }])}
          >
            <Icon name="plus" />
            {t('projects.addMilestone')}
          </Button>
        </fieldset>
        <p className="text-sm text-ink-muted">{t('templates.daysHelp')}</p>
        {failure ? (
          <p role="alert" className="text-danger">
            {errors.phases ?? failure}
          </p>
        ) : null}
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

function TypeDialog({ type, onClose }: { type: DeliverableType | null; onClose: () => void }) {
  const { t } = useI18n();
  const { run, errors, failure } = useSubmit(onClose);
  const [names, setNames] = useState({ name_en: type?.name_en ?? '', name_ar: type?.name_ar ?? '' });
  const [fields, setFields] = useState<(FieldSpec & { options: string })[]>(
    () => type?.fields.map((f) => ({ ...f, options: (f.choices ?? []).join(', ') })) ?? [],
  );
  const setField = (i: number, next: FieldSpec & { options: string }) =>
    setFields(fields.map((f, j) => (j === i ? next : f)));
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const body = {
      ...names,
      fields: fields.map(({ options, ...f }) => ({
        ...f,
        choices:
          f.kind === 'choice'
            ? options
                .split(/[,،]/)
                .map((c) => c.trim())
                .filter(Boolean)
            : [],
      })),
    };
    await run(() =>
      type
        ? api.PUT('/api/v1/deliverable-types/{type_id}', { params: { path: { type_id: type.id } }, body })
        : api.POST('/api/v1/deliverable-types', { body }),
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t(type ? 'deliverableTypes.edit' : 'deliverableTypes.new')}
    >
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="type-name-en"
            label={t('templates.nameEn')}
            value={names.name_en}
            error={errors.name_en}
            onChange={(e) => setNames({ ...names, name_en: e.target.value })}
          />
          <TextField
            id="type-name-ar"
            dir="rtl"
            label={t('templates.nameAr')}
            value={names.name_ar}
            onChange={(e) => setNames({ ...names, name_ar: e.target.value })}
          />
        </div>
        <h3 className="font-semibold">{t('deliverableTypes.fields')}</h3>
        <ol className="flex flex-col gap-2">
          {fields.map((f, i) => (
            <li key={i} className="grid gap-2 rounded-md border border-line p-3 sm:grid-cols-[8rem_1fr_1fr_8rem_auto]">
              <TextField
                id={`field-${i}-key`}
                label={t('deliverableTypes.key')}
                value={f.key}
                onChange={(e) => setField(i, { ...f, key: e.target.value })}
              />
              <TextField
                id={`field-${i}-label`}
                label={t('deliverableTypes.label')}
                value={f.label_en ?? ''}
                onChange={(e) => setField(i, { ...f, label_en: e.target.value })}
              />
              <TextField
                id={`field-${i}-label-ar`}
                dir="rtl"
                label={t('deliverableTypes.labelAr')}
                value={f.label_ar ?? ''}
                onChange={(e) => setField(i, { ...f, label_ar: e.target.value })}
              />
              <SelectField
                id={`field-${i}-kind`}
                label={t('deliverableTypes.kind')}
                value={f.kind}
                options={KINDS.map((k) => ({ value: k, label: t(`fieldKind.${k}` as MessageKey) }))}
                onChange={(e) => setField(i, { ...f, kind: e.target.value as FieldSpec['kind'] })}
              />
              <Button
                variant="ghost"
                compact
                className="self-end"
                aria-label={t('deliverableTypes.removeField', { key: f.key })}
                onClick={() => setFields(fields.filter((_, j) => j !== i))}
              >
                <Icon name="close" />
              </Button>
              <label htmlFor={`field-${i}-required`} className="flex items-center gap-2 sm:col-span-2">
                <input
                  id={`field-${i}-required`}
                  type="checkbox"
                  checked={f.required ?? false}
                  onChange={(e) => setField(i, { ...f, required: e.target.checked })}
                />
                {t('deliverableTypes.required')}
              </label>
              {f.kind === 'choice' ? (
                <TextField
                  id={`field-${i}-options`}
                  label={t('deliverableTypes.options')}
                  className="sm:col-span-3"
                  value={f.options}
                  onChange={(e) => setField(i, { ...f, options: e.target.value })}
                />
              ) : null}
            </li>
          ))}
        </ol>
        <Button
          className="self-start"
          onClick={() =>
            setFields([
              ...fields,
              { key: '', label_en: '', label_ar: '', kind: 'text', required: false, choices: [], options: '' },
            ])
          }
        >
          <Icon name="plus" />
          {t('deliverableTypes.addField')}
        </Button>
        {failure ? (
          <p role="alert" className="text-danger">
            {errors.fields ?? failure}
          </p>
        ) : null}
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

export function DeliverySettingsPage() {
  const { t, locale } = useI18n();
  const templates = $api.useQuery('get', '/api/v1/project-templates');
  const types = $api.useQuery('get', '/api/v1/deliverable-types');
  const [template, setTemplate] = useState<Template | 'new' | null>(null);
  const [type, setType] = useState<DeliverableType | 'new' | null>(null);
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('deliverySettings.title')}</h1>
      <div className="flex flex-col gap-8">
        <section aria-labelledby="templates-heading" className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="templates-heading" className="text-heading-sm font-semibold">
              {t('templates.title')}
            </h2>
            <Button onClick={() => setTemplate('new')}>
              <Icon name="plus" />
              {t('templates.new')}
            </Button>
          </div>
          {(templates.data ?? []).length === 0 ? (
            <EmptyState title={t('templates.empty')} body={t('templates.emptyBody')} />
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
              {(templates.data ?? []).map((x) => (
                <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <span>
                    <bdi className="font-medium">{typeName(x, locale)}</bdi>
                    <span className="text-ink-secondary">
                      {' '}
                      · {t('templates.summary', { phases: x.phases.length, tasks: x.task_count })}
                    </span>
                  </span>
                  <Button compact onClick={() => setTemplate(x)}>
                    <Icon name="edit" />
                    {t('common.edit')}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section aria-labelledby="types-heading" className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="types-heading" className="text-heading-sm font-semibold">
              {t('deliverableTypes.title')}
            </h2>
            <Button onClick={() => setType('new')}>
              <Icon name="plus" />
              {t('deliverableTypes.new')}
            </Button>
          </div>
          {(types.data ?? []).length === 0 ? (
            <EmptyState title={t('deliverableTypes.empty')} body={t('deliverableTypes.emptyBody')} />
          ) : (
            <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
              {(types.data ?? []).map((x) => (
                <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
                  <span>
                    <bdi className="font-medium">{typeName(x, locale)}</bdi>
                    <span className="text-ink-secondary">
                      {' '}
                      · {t('deliverableTypes.summary', { count: x.fields.length })}
                    </span>
                  </span>
                  <Button compact onClick={() => setType(x)}>
                    <Icon name="edit" />
                    {t('common.edit')}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
      {template ? (
        <TemplateDialog
          key={template === 'new' ? 'new' : template.id}
          template={template === 'new' ? null : template}
          onClose={() => setTemplate(null)}
        />
      ) : null}
      {type ? (
        <TypeDialog
          key={type === 'new' ? 'new' : type.id}
          type={type === 'new' ? null : type}
          onClose={() => setType(null)}
        />
      ) : null}
    </>
  );
}
