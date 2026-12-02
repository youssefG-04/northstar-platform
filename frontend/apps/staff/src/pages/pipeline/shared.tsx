/** Shared pieces of the sales screens (S1.3): money input, custom fields, activities, the close dialog. */
import { $api, api, ProblemError, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Button,
  Dialog,
  EmptyState,
  Icon,
  SelectField,
  StatusBadge,
  TextAreaField,
  TextField,
  type Tone,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { errorMessage, serverErrors, type ServerErrors } from '../clients/shared';

export type Opportunity = Schemas['OpportunityOut'];
export type Lead = Schemas['LeadOut'];
export type Activity = Schemas['ActivityOut'];
export type CustomField = Schemas['CustomFieldOut'];
export type CustomEntity = CustomField['entity'];

export const OUTCOME_TONE: Record<string, Tone> = { open: 'info', won: 'success', lost: 'neutral' };
export const LEAD_TONE: Record<string, Tone> = {
  new: 'info',
  contacted: 'info',
  qualified: 'success',
  disqualified: 'neutral',
  converted: 'success',
};

export const nameIn = (n: { en: string; ar: string }, locale: string) =>
  (locale === 'ar' ? n.ar || n.en : n.en || n.ar) || '';

/** Fraction digits of a currency (2 for EGP, 3 for KWD, 0 for JPY), from the platform's own data. */
export function fractionDigits(currency: string): number {
  try {
    return new Intl.NumberFormat('en', { style: 'currency', currency }).resolvedOptions().maximumFractionDigits ?? 2;
  } catch {
    return 2;
  }
}

/** "15,000.50" -> 1500050 minor units; null when the text is not an exact non-negative amount. */
export function toMinor(text: string, currency: string): number | null {
  const cleaned = text.replace(/[,٬\s]/g, '').replace('٫', '.');
  if (!/^\d+(\.\d+)?$/.test(cleaned)) return cleaned === '' ? 0 : null;
  const digits = fractionDigits(currency);
  const [whole = '0', fraction = ''] = cleaned.split('.');
  if (fraction.length > digits) return null;
  return Number(whole) * 10 ** digits + Number(fraction.padEnd(digits, '0') || '0');
}

export function toMajor(minor: number, currency: string): string {
  const digits = fractionDigits(currency);
  return (minor / 10 ** digits).toFixed(digits);
}

export function useCustomFields(entity: CustomEntity) {
  const fields = $api.useQuery('get', '/api/v1/crm/custom-fields', { params: { query: { entity } } });
  return (fields.data ?? []).filter((f) => !f.archived);
}

const fieldLabel = (f: CustomField, locale: string) =>
  locale === 'ar' ? f.label_ar || f.label_en : f.label_en || f.label_ar;

/** Inputs for an entity's custom fields; values keyed by field key. */
export function CustomFieldInputs({
  entity,
  values,
  onChange,
  errors,
}: {
  entity: CustomEntity;
  values: Record<string, unknown>;
  onChange: (values: Record<string, unknown>) => void;
  errors: Record<string, string>;
}) {
  const { t, locale } = useI18n();
  const fields = useCustomFields(entity);
  const set = (key: string, value: unknown) => onChange({ ...values, [key]: value === '' ? null : value });
  return (
    <>
      {fields.map((f) => {
        const id = `custom-${f.key}`;
        const common = { id, label: fieldLabel(f, locale), required: f.required, error: errors[`custom.${f.key}`] };
        const value = values[f.key];
        if (f.kind === 'select') {
          return (
            <SelectField
              key={f.key}
              {...common}
              value={typeof value === 'string' ? value : ''}
              options={[
                { value: '', label: '—' },
                ...f.options.map((o) => ({
                  value: o.value,
                  label: (locale === 'ar' ? o.ar || o.en : o.en || o.ar) || o.value,
                })),
              ]}
              onChange={(e) => set(f.key, e.target.value)}
            />
          );
        }
        if (f.kind === 'checkbox') {
          return (
            <label key={f.key} htmlFor={id} className="flex items-center gap-2 text-sm font-medium">
              <input id={id} type="checkbox" checked={value === true} onChange={(e) => set(f.key, e.target.checked)} />
              {common.label}
            </label>
          );
        }
        return (
          <TextField
            key={f.key}
            {...common}
            type={f.kind === 'date' ? 'date' : 'text'}
            inputMode={f.kind === 'number' ? 'decimal' : undefined}
            dir={f.kind === 'text' ? 'auto' : 'ltr'}
            value={value === undefined || value === null ? '' : String(value)}
            onChange={(e) => set(f.key, e.target.value)}
          />
        );
      })}
      {Object.entries(errors)
        .filter(([k]) => k.startsWith('custom.') && !fields.some((f) => `custom.${f.key}` === k))
        .map(([k, message]) => (
          <p key={k} role="alert" className="text-sm text-danger">
            {message}
          </p>
        ))}
      {fields.length === 0 ? null : <span className="sr-only">{t('custom.title')}</span>}
    </>
  );
}

/** Read-only custom values for record pages. */
export function CustomFieldValues({ entity, values }: { entity: CustomEntity; values: Record<string, unknown> }) {
  const { t, locale, number, date } = useI18n();
  const fields = useCustomFields(entity);
  if (!fields.length) return null;
  return (
    <>
      {fields.map((f) => {
        const value = values[f.key];
        let shown = '';
        if (value !== undefined && value !== null) {
          if (f.kind === 'select') {
            const option = f.options.find((o) => o.value === value);
            shown = option
              ? (locale === 'ar' ? option.ar || option.en : option.en || option.ar) || option.value
              : String(value);
          } else if (f.kind === 'checkbox') shown = value === true ? t('custom.yes') : '';
          else if (f.kind === 'number') shown = number(Number(value));
          else if (f.kind === 'date') shown = date(String(value));
          else shown = String(value);
        }
        return (
          <div key={f.key} className="flex flex-col gap-1">
            <dt className="text-sm text-ink-muted">{fieldLabel(f, locale)}</dt>
            <dd className="text-ink">
              {shown ? <bdi>{shown}</bdi> : <span className="text-ink-muted">{t('client.notSet')}</span>}
            </dd>
          </div>
        );
      })}
    </>
  );
}

export function FieldErrors({ errors }: { errors: ServerErrors }) {
  const { t } = useI18n();
  const items = Object.values(errors.fields);
  return (
    <>
      {items.length ? (
        <div role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
          <p className="font-semibold">{t('form.errorSummary', { count: items.length })}</p>
          <ul className="mt-1 list-disc ps-5">
            {Object.entries(errors.fields).map(([k, m]) => (
              <li key={k}>{m}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {errors.stale ? (
        <p role="alert" className="rounded-md border border-warning-border bg-warning-bg p-3 text-warning">
          {t('crm.conflict.stale')}
        </p>
      ) : null}
      {errors.other ? (
        <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
          {errors.other}
        </p>
      ) : null}
    </>
  );
}

/** L-4: closing needs confirmation, and Lost needs a reason. */
export function CloseDialog({
  opportunity,
  stage,
  onClose,
}: {
  opportunity: Opportunity;
  stage: { id: string; outcome: string; name: string };
  onClose: () => void;
}) {
  const { t, money } = useI18n();
  const queryClient = useQueryClient();
  const [reason, setReason] = useState('');
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const [busy, setBusy] = useState(false);
  const lost = stage.outcome === 'lost';
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    try {
      await api.POST('/api/v1/opportunities/{opportunity_id}/move-stage', {
        params: { path: { opportunity_id: opportunity.id }, header: { 'If-Match': `"${opportunity.version}"` } },
        body: { stage_id: stage.id, confirmed: true, lost_reason: reason },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(serverErrors(error, t, t('state.error.title')));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && onClose()}
      title={t(lost ? 'pipeline.close.lostTitle' : 'pipeline.close.wonTitle')}
      description={t('pipeline.close.body', {
        name: opportunity.name,
        stage: stage.name,
        value: money(opportunity.value_minor, opportunity.currency),
      })}
    >
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        <FieldErrors errors={errors} />
        {lost ? (
          <TextAreaField
            id="lost-reason"
            label={t('pipeline.close.reason')}
            required
            error={errors.fields.lost_reason}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="submit" variant={lost ? 'danger' : 'primary'} busy={busy} disabled={lost && !reason.trim()}>
            {t(lost ? 'pipeline.close.confirmLost' : 'pipeline.close.confirmWon')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

type Links = { company_id?: string; contact_id?: string; lead_id?: string; opportunity_id?: string };
const KINDS = ['call', 'meeting', 'email', 'task'] as const;

/** Activities of a record: list, add, complete (FR-CRM-04). */
export function ActivitiesPanel({ links, canAdd }: { links: Links; canAdd: boolean }) {
  const { t, date } = useI18n();
  const queryClient = useQueryClient();
  const query: Record<string, string> = {};
  for (const [k, v] of Object.entries(links)) if (v) query[`filter[${k}]`] = v;
  const activities = $api.useQuery('get', '/api/v1/activities', { params: { query: { ...query, limit: 100 } } });
  const [adding, setAdding] = useState(false);
  const [kind, setKind] = useState<string>('call');
  const [subject, setSubject] = useState('');
  const [due, setDue] = useState('');
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const add = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await api.POST('/api/v1/activities', {
        body: { kind, subject, due_at: due ? new Date(due).toISOString() : null, ...links },
      });
      setAdding(false);
      setSubject('');
      setDue('');
      await queryClient.invalidateQueries();
    } catch (error) {
      setErrors(serverErrors(error, t, t('state.error.title')));
    }
  };
  const finish = async (a: Activity) => {
    try {
      await api.POST('/api/v1/activities/{activity_id}/finish', {
        params: { path: { activity_id: a.id }, header: { 'If-Match': `"${a.version}"` } },
        body: { status: 'done', outcome: '' },
      });
    } catch (error) {
      if (!(error instanceof ProblemError)) throw error;
    }
    await queryClient.invalidateQueries();
  };
  const items = activities.data?.items ?? [];
  return (
    <section aria-labelledby="activities-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="activities-title" className="text-heading-sm font-semibold">
          {t('activity.title')}
        </h2>
        {canAdd ? (
          <Button onClick={() => setAdding(true)}>
            <Icon name="plus" />
            {t('activity.add')}
          </Button>
        ) : null}
      </div>
      {items.length === 0 ? (
        <div className="rounded-lg border border-line bg-surface">
          <EmptyState title={t('activity.empty.title')} body={t('activity.empty.body')} />
        </div>
      ) : (
        <ul className="flex flex-col divide-y divide-line rounded-lg border border-line bg-surface">
          {items.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center gap-3 px-4 py-3">
              <StatusBadge
                tone={a.status === 'done' ? 'success' : a.status === 'open' ? 'info' : 'neutral'}
                label={t(`activity.kind.${a.kind}` as MessageKey)}
              />
              <span className="min-w-0 flex-1">
                <bdi className={a.status === 'done' ? 'text-ink-secondary line-through' : 'font-medium'}>
                  {a.subject}
                </bdi>
                <span className="block text-sm text-ink-muted">
                  {a.due_at ? t('activity.due', { date: date(a.due_at) }) : null}{' '}
                  {a.owner ? <bdi>· {a.owner.name}</bdi> : null}
                </span>
              </span>
              {a.status === 'open' && a.can_edit ? (
                <Button
                  compact
                  onClick={() => void finish(a)}
                  aria-label={t('activity.complete', { subject: a.subject })}
                >
                  <Icon name="check" />
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      )}
      {adding ? (
        <Dialog open onOpenChange={setAdding} title={t('activity.add')}>
          <form noValidate onSubmit={(e) => void add(e)} className="flex flex-col gap-4">
            <FieldErrors errors={errors} />
            <SelectField
              id="activity-kind"
              label={t('activity.kind')}
              value={kind}
              options={KINDS.map((k) => ({ value: k, label: t(`activity.kind.${k}`) }))}
              onChange={(e) => setKind(e.target.value)}
            />
            <TextField
              id="activity-subject"
              label={t('activity.subject')}
              required
              dir="auto"
              value={subject}
              error={errors.fields.subject}
              onChange={(e) => setSubject(e.target.value)}
            />
            <TextField
              id="activity-due"
              label={t('activity.dueLabel')}
              type="datetime-local"
              value={due}
              onChange={(e) => setDue(e.target.value)}
            />
            <div className="flex justify-end gap-2">
              <Button onClick={() => setAdding(false)}>{t('common.cancel')}</Button>
              <Button type="submit" variant="primary">
                {t('activity.save')}
              </Button>
            </div>
          </form>
        </Dialog>
      ) : null}
    </section>
  );
}

export function OpportunityLink({ id, name }: { id: string; name: string }) {
  return (
    <Link
      to="/opportunities/$opportunityId"
      params={{ opportunityId: id }}
      className="font-medium text-brand-text hover:underline"
    >
      <bdi>{name}</bdi>
    </Link>
  );
}

export { errorMessage };
