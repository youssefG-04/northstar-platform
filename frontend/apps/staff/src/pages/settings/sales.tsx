/** Sales settings (`crm.settings`): pipelines and stages, lead sources, custom fields. */
import { $api, api, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, Icon, SelectField, StatusBadge, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent, type ReactNode } from 'react';

import { serverErrors, type ServerErrors } from '../clients/shared';
import { FieldErrors, nameIn } from '../pipeline/shared';

type Pipeline = Schemas['PipelineOut'];
type StageDraft = { id?: string | null; name_en: string; name_ar: string; probability: number; outcome: string };
const OUTCOMES = ['open', 'won', 'lost'] as const;
const ENTITIES = ['companies', 'contacts', 'leads', 'opportunities'] as const;
const KINDS = ['text', 'number', 'date', 'select', 'checkbox'] as const;

function Panel({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  const id = `settings-${title.replace(/\W+/g, '-')}`;
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id={id} className="text-heading-sm font-semibold">
          {title}
        </h2>
        {action}
      </div>
      <div className="rounded-lg border border-line bg-surface px-4">{children}</div>
    </section>
  );
}

function useSave() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<unknown>, done: () => void) => {
    setBusy(true);
    setErrors({ fields: {} });
    try {
      await work();
      await queryClient.invalidateQueries();
      done();
    } catch (error) {
      setErrors(serverErrors(error, t, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return { errors, busy, run };
}

function PipelineDialog({ pipeline, onClose }: { pipeline?: Pipeline; onClose: () => void }) {
  const { t } = useI18n();
  const { errors, busy, run } = useSave();
  const [nameEn, setNameEn] = useState(pipeline?.name_en ?? '');
  const [nameAr, setNameAr] = useState(pipeline?.name_ar ?? '');
  const [stages, setStages] = useState<StageDraft[]>(
    pipeline?.stages
      .filter((s) => !s.archived)
      .map((s) => ({
        id: s.id,
        name_en: s.name_en,
        name_ar: s.name_ar,
        probability: s.probability,
        outcome: s.outcome,
      })) ?? [
      { name_en: 'Open', name_ar: 'مفتوحة', probability: 20, outcome: 'open' },
      { name_en: 'Won', name_ar: 'مكسوبة', probability: 100, outcome: 'won' },
      { name_en: 'Lost', name_ar: 'خاسرة', probability: 0, outcome: 'lost' },
    ],
  );
  const update = (i: number, patch: Partial<StageDraft>) =>
    setStages((s) => s.map((x, j) => (j === i ? { ...x, ...patch } : x)));
  const move = (i: number, by: number) =>
    setStages((s) => {
      const next = [...s];
      const [item] = next.splice(i, 1);
      if (item) next.splice(Math.max(0, Math.min(next.length, i + by)), 0, item);
      return next;
    });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const body = { name_en: nameEn, name_ar: nameAr, stages };
    void run(
      () =>
        pipeline
          ? api.PUT('/api/v1/crm/pipelines/{pipeline_id}', {
              params: { path: { pipeline_id: pipeline.id } },
              body: { ...body, is_default: pipeline.is_default },
            })
          : api.POST('/api/v1/crm/pipelines', { body: { ...body, is_default: false } }),
      onClose,
    );
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t(pipeline ? 'settings.pipeline.edit' : 'settings.pipeline.new')}
    >
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <FieldErrors errors={errors} />
        <TextField
          id="pipeline-en"
          label={t('client.field.nameEn')}
          dir="ltr"
          value={nameEn}
          onChange={(e) => setNameEn(e.target.value)}
        />
        <TextField
          id="pipeline-ar"
          label={t('client.field.nameAr')}
          dir="rtl"
          lang="ar"
          value={nameAr}
          onChange={(e) => setNameAr(e.target.value)}
        />
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-1 text-sm font-medium">{t('settings.pipeline.stages')}</legend>
          {stages.map((s, i) => (
            <div key={s.id ?? `new-${i}`} className="flex flex-col gap-2 rounded-md border border-line p-3">
              <div className="grid gap-2 sm:grid-cols-2">
                <TextField
                  id={`stage-en-${i}`}
                  label={t('client.field.nameEn')}
                  dir="ltr"
                  value={s.name_en}
                  onChange={(e) => update(i, { name_en: e.target.value })}
                />
                <TextField
                  id={`stage-ar-${i}`}
                  label={t('client.field.nameAr')}
                  dir="rtl"
                  lang="ar"
                  value={s.name_ar}
                  onChange={(e) => update(i, { name_ar: e.target.value })}
                />
                <SelectField
                  id={`stage-outcome-${i}`}
                  label={t('settings.stage.outcome')}
                  value={s.outcome}
                  options={OUTCOMES.map((o) => ({ value: o, label: t(`settings.outcome.${o}`) }))}
                  onChange={(e) =>
                    update(i, {
                      outcome: e.target.value,
                      probability: e.target.value === 'won' ? 100 : e.target.value === 'lost' ? 0 : s.probability,
                    })
                  }
                />
                <TextField
                  id={`stage-prob-${i}`}
                  label={t('opportunity.field.probability')}
                  inputMode="numeric"
                  dir="ltr"
                  value={String(s.probability)}
                  onChange={(e) => update(i, { probability: Number(e.target.value.replace(/\D/g, '') || 0) })}
                />
              </div>
              <div className="flex justify-end gap-1">
                <Button
                  compact
                  variant="ghost"
                  disabled={i === 0}
                  onClick={() => move(i, -1)}
                  aria-label={t('settings.stage.up', { name: s.name_en || s.name_ar })}
                >
                  ↑
                </Button>
                <Button
                  compact
                  variant="ghost"
                  disabled={i === stages.length - 1}
                  onClick={() => move(i, 1)}
                  aria-label={t('settings.stage.down', { name: s.name_en || s.name_ar })}
                >
                  ↓
                </Button>
                <Button
                  compact
                  variant="ghost"
                  onClick={() => setStages((x) => x.filter((_, j) => j !== i))}
                  aria-label={t('settings.stage.remove', { name: s.name_en || s.name_ar })}
                >
                  <Icon name="close" />
                </Button>
              </div>
            </div>
          ))}
          <Button
            onClick={() =>
              setStages((s) => [
                ...s.slice(0, -2),
                { name_en: '', name_ar: '', probability: 50, outcome: 'open' },
                ...s.slice(-2),
              ])
            }
          >
            <Icon name="plus" />
            {t('settings.stage.add')}
          </Button>
        </fieldset>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={busy}>
            {t('client.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function FieldDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const { errors, busy, run } = useSave();
  const [entity, setEntity] = useState<string>('companies');
  const [kind, setKind] = useState<string>('text');
  const [key, setKey] = useState('');
  const [labelEn, setLabelEn] = useState('');
  const [labelAr, setLabelAr] = useState('');
  const [required, setRequired] = useState(false);
  const [options, setOptions] = useState('');
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const parsed = options
      .split('\n')
      .map((line) => line.split('|').map((x) => x.trim()))
      .filter(([value]) => value)
      .map(([value = '', en = '', ar = '']) => ({ value, en, ar }));
    void run(
      () =>
        api.POST('/api/v1/crm/custom-fields', {
          body: {
            entity,
            key,
            kind,
            label_en: labelEn,
            label_ar: labelAr,
            required,
            options: kind === 'select' ? parsed : [],
          },
        }),
      onClose,
    );
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('settings.field.new')}>
      <form noValidate onSubmit={submit} className="flex flex-col gap-4">
        <FieldErrors errors={errors} />
        <SelectField
          id="field-entity"
          label={t('settings.field.entity')}
          value={entity}
          options={ENTITIES.map((e) => ({ value: e, label: t(`settings.entity.${e}`) }))}
          onChange={(e) => setEntity(e.target.value)}
        />
        <SelectField
          id="field-kind"
          label={t('settings.field.kind')}
          value={kind}
          options={KINDS.map((k) => ({ value: k, label: t(`settings.kind.${k}`) }))}
          onChange={(e) => setKind(e.target.value)}
        />
        <TextField
          id="field-key"
          label={t('settings.field.key')}
          hint={t('settings.field.keyHint')}
          dir="ltr"
          value={key}
          error={errors.fields.key}
          onChange={(e) => setKey(e.target.value)}
        />
        <TextField
          id="field-label-en"
          label={t('client.field.nameEn')}
          dir="ltr"
          value={labelEn}
          onChange={(e) => setLabelEn(e.target.value)}
        />
        <TextField
          id="field-label-ar"
          label={t('client.field.nameAr')}
          dir="rtl"
          lang="ar"
          value={labelAr}
          onChange={(e) => setLabelAr(e.target.value)}
        />
        {kind === 'select' ? (
          <label htmlFor="field-options" className="flex flex-col gap-1 text-sm font-medium">
            {t('settings.field.options')}
            <textarea
              id="field-options"
              rows={4}
              dir="ltr"
              className="rounded-sm border border-input bg-surface px-3 py-2 text-md font-normal"
              value={options}
              onChange={(e) => setOptions(e.target.value)}
              placeholder="gold | Gold | ذهبي"
            />
            <span className="font-normal text-ink-muted">{t('settings.field.optionsHint')}</span>
          </label>
        ) : null}
        <label htmlFor="field-required" className="flex items-center gap-2 text-sm font-medium">
          <input
            id="field-required"
            type="checkbox"
            checked={required}
            onChange={(e) => setRequired(e.target.checked)}
          />
          {t('settings.field.required')}
        </label>
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={busy}>
            {t('client.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function SalesSettingsPage() {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const pipelines = $api.useQuery('get', '/api/v1/crm/pipelines');
  const sources = $api.useQuery('get', '/api/v1/crm/sources');
  const fields = $api.useQuery('get', '/api/v1/crm/custom-fields');
  const [editing, setEditing] = useState<Pipeline | 'new' | null>(null);
  const [addingField, setAddingField] = useState(false);
  const [source, setSource] = useState('');
  const addSource = async (event: FormEvent) => {
    event.preventDefault();
    if (!source.trim()) return;
    await api.POST('/api/v1/crm/sources', {
      body: { [locale === 'ar' ? 'name_ar' : 'name_en']: source, archived: false },
    });
    setSource('');
    await queryClient.invalidateQueries();
  };
  const archiveSource = async (id: string, nameEn: string, nameAr: string, archived: boolean) => {
    await api.PATCH('/api/v1/crm/sources/{source_id}', {
      params: { path: { source_id: id } },
      body: { name_en: nameEn, name_ar: nameAr, archived },
    });
    await queryClient.invalidateQueries();
  };
  return (
    <>
      <h1 className="mb-6 text-heading-lg font-semibold">{t('settings.sales.title')}</h1>
      <div className="flex flex-col gap-8">
        <Panel
          title={t('settings.pipelines')}
          action={
            <Button onClick={() => setEditing('new')}>
              <Icon name="plus" />
              {t('settings.pipeline.new')}
            </Button>
          }
        >
          <ul className="divide-y divide-line">
            {(pipelines.data ?? []).map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 py-3">
                <span className="flex-1">
                  <bdi className="font-medium">{nameIn({ en: p.name_en, ar: p.name_ar }, locale)}</bdi>
                  {p.is_default ? (
                    <span className="ms-2 text-sm text-ink-muted">{t('settings.pipeline.default')}</span>
                  ) : null}
                  <span className="mt-1 flex flex-wrap gap-1">
                    {p.stages
                      .filter((s) => !s.archived)
                      .map((s) => (
                        <StatusBadge
                          key={s.id}
                          tone={s.outcome === 'won' ? 'success' : s.outcome === 'lost' ? 'neutral' : 'info'}
                          label={`${nameIn({ en: s.name_en, ar: s.name_ar }, locale)} ${s.probability}%`}
                        />
                      ))}
                  </span>
                </span>
                <Button
                  compact
                  onClick={() => setEditing(p)}
                  aria-label={t('settings.pipeline.editNamed', { name: p.name_en || p.name_ar })}
                >
                  <Icon name="edit" />
                </Button>
              </li>
            ))}
          </ul>
        </Panel>
        <Panel title={t('settings.sources')}>
          <ul className="divide-y divide-line">
            {(sources.data ?? []).map((s) => (
              <li key={s.id} className="flex items-center justify-between gap-3 py-2">
                <bdi className={s.archived ? 'text-ink-muted line-through' : ''}>
                  {nameIn({ en: s.name_en, ar: s.name_ar }, locale)}
                </bdi>
                <Button
                  compact
                  variant="ghost"
                  onClick={() => void archiveSource(s.id, s.name_en, s.name_ar, !s.archived)}
                >
                  {t(s.archived ? 'settings.restore' : 'settings.archive')}
                </Button>
              </li>
            ))}
          </ul>
          <form onSubmit={(e) => void addSource(e)} className="flex items-end gap-2 py-3">
            <TextField
              id="source-new"
              label={t('settings.source.new')}
              className="flex-1"
              dir="auto"
              value={source}
              onChange={(e) => setSource(e.target.value)}
            />
            <Button type="submit">{t('settings.add')}</Button>
          </form>
        </Panel>
        <Panel
          title={t('settings.fields')}
          action={
            <Button onClick={() => setAddingField(true)}>
              <Icon name="plus" />
              {t('settings.field.new')}
            </Button>
          }
        >
          {(fields.data ?? []).length === 0 ? (
            <p className="py-4 text-ink-secondary">{t('settings.fields.empty')}</p>
          ) : (
            <ul className="divide-y divide-line">
              {(fields.data ?? []).map((f) => (
                <li key={f.id} className="flex flex-wrap items-center gap-3 py-2">
                  <bdi className="flex-1 font-medium">
                    {locale === 'ar' ? f.label_ar || f.label_en : f.label_en || f.label_ar}
                  </bdi>
                  <span className="text-sm text-ink-secondary">
                    {t(`settings.entity.${f.entity}` as MessageKey)} · {t(`settings.kind.${f.kind}` as MessageKey)}
                    {f.required ? ` · ${t('settings.field.required')}` : ''}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
      {editing ? (
        <PipelineDialog {...(editing === 'new' ? {} : { pipeline: editing })} onClose={() => setEditing(null)} />
      ) : null}
      {addingField ? <FieldDialog onClose={() => setAddingField(false)} /> : null}
    </>
  );
}
