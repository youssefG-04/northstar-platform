/**
 * CSV import (rule N-22: all-or-nothing with per-row errors; onboarding import step of SCREEN_SPECIFICATIONS S-02).
 * 1. choose a file -> 2. the server checks every row (nothing is saved) -> 3. import, with one Idempotency-Key per
 * checked file, so a retried click never imports twice.
 */
import { api, newIdempotencyKey, ProblemError, type Schemas } from '@northstar/api-client';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, Dialog, Icon } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useId, useState } from 'react';

import { errorMessage } from './shared';

type Entity = 'companies' | 'contacts' | 'leads';
type Report = Schemas['ImportOut'];

const COLUMN_LABELS: Record<string, MessageKey> = {
  file: 'import.column.file',
  name_en: 'client.field.nameEn',
  name_ar: 'client.field.nameAr',
  lifecycle: 'client.field.lifecycle',
  industry: 'client.field.industry',
  website: 'client.field.website',
  email: 'client.field.email',
  phone: 'client.field.phone',
  tax_id: 'client.field.taxId',
  notes: 'client.field.notes',
  owner_email: 'import.column.ownerEmail',
  account_manager_email: 'import.column.accountManagerEmail',
  company: 'contact.field.company',
  name: 'contact.field.name',
  job_title: 'contact.field.jobTitle',
  preferred_channel: 'contact.field.channel',
  company_name: 'lead.field.company',
  contact_name: 'lead.field.contact',
  source: 'lead.field.source',
  status: 'lead.field.status',
  priority: 'lead.field.priority',
  value: 'lead.field.value',
  currency: 'opportunity.field.currency',
  next_followup: 'lead.field.followup',
};

export function ImportDialog({ entity, onClose }: { entity: Entity | null; onClose: () => void }) {
  const { t, locale, number } = useI18n();
  const queryClient = useQueryClient();
  const fileId = useId();
  const [text, setText] = useState<string | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [key, setKey] = useState<string>('');
  const [done, setDone] = useState<number | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const reset = () => {
    setText(null);
    setReport(null);
    setDone(null);
    setFailure(null);
  };
  const close = () => {
    reset();
    onClose();
  };
  if (!entity) return null;

  const run = async (mode: 'validate' | 'commit') => {
    if (text === null) return;
    setBusy(true);
    setFailure(null);
    try {
      const response = await api.POST(`/api/v1/${entity}/import`, {
        body: { csv: text, mode },
        params: { header: mode === 'commit' ? { 'Idempotency-Key': key } : {} },
      });
      const result = response.data ?? null;
      if (mode === 'validate') {
        setReport(result);
        setKey(newIdempotencyKey());
      } else if (result) {
        setDone(result.created);
        await queryClient.invalidateQueries();
      }
    } catch (error) {
      if (error instanceof ProblemError && error.code === 'validation.invalid' && error.body.errors) {
        // The data changed between check and import (for example a duplicate created meanwhile): show the rows.
        setReport({
          entity,
          rows: Number(error.body.rows ?? 0),
          created: 0,
          committed: false,
          ignored_columns: [],
          errors: error.body.errors.map((e) => ({
            row: Number(e.row ?? 1),
            field: e.field ?? 'file',
            code: e.code ?? 'invalid',
          })),
        });
      } else {
        setFailure(
          error instanceof ProblemError ? (error.body.title ?? t('state.error.title')) : t('state.error.title'),
        );
      }
    } finally {
      setBusy(false);
    }
  };

  const ok = report !== null && report.errors.length === 0;
  return (
    <Dialog
      open
      onOpenChange={(open) => !open && close()}
      title={t(
        entity === 'companies'
          ? 'import.title.companies'
          : entity === 'leads'
            ? 'import.title.leads'
            : 'import.title.contacts',
      )}
      description={t('import.body')}
    >
      <div className="flex flex-col gap-4">
        <a
          className="inline-flex items-center gap-2 self-start text-brand-text underline"
          href={`/api/v1/crm/import-template?entity=${entity}&lang=${locale}`}
        >
          <Icon name="download" />
          {t('import.template')}
        </a>
        <div className="flex flex-col gap-1">
          <label htmlFor={fileId} className="text-sm font-medium">
            {t('import.file')}
          </label>
          <input
            id={fileId}
            type="file"
            accept=".csv,text/csv"
            className="text-md text-ink file:me-3 file:rounded-sm file:border file:border-input file:bg-surface file:px-3 file:py-1 file:text-ink"
            onChange={(event) => {
              reset();
              const file = event.target.files?.[0];
              if (file) void file.text().then(setText);
            }}
          />
        </div>
        {failure ? (
          <p role="alert" className="rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
            {failure}
          </p>
        ) : null}
        {done !== null ? (
          <p role="status" className="rounded-md border border-success-border bg-success-bg p-3 text-success">
            {t('import.done', { count: done })}
          </p>
        ) : report ? (
          <div role="status" className="flex flex-col gap-3">
            <p className={ok ? 'text-success' : 'text-danger'}>
              {ok ? t('import.ready', { count: report.rows }) : t('import.failed', { count: report.errors.length })}
            </p>
            {report.ignored_columns.length ? (
              <p className="text-ink-secondary">
                {t('import.ignored', { columns: report.ignored_columns.join(locale === 'ar' ? '، ' : ', ') })}
              </p>
            ) : null}
            {report.errors.length ? (
              <div className="max-h-64 overflow-auto rounded-md border border-line">
                <table className="w-full text-sm">
                  <thead className="bg-subtle text-start">
                    <tr>
                      <th scope="col" className="px-3 py-2 text-start font-semibold">
                        {t('import.col.row')}
                      </th>
                      <th scope="col" className="px-3 py-2 text-start font-semibold">
                        {t('import.col.column')}
                      </th>
                      <th scope="col" className="px-3 py-2 text-start font-semibold">
                        {t('import.col.problem')}
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {report.errors.map((e) => (
                      <tr key={`${e.row}-${e.field}-${e.code}`} className="border-t border-line">
                        <td className="ns-tabular px-3 py-2">{number(e.row)}</td>
                        <td className="px-3 py-2">
                          {COLUMN_LABELS[e.field] ? t(COLUMN_LABELS[e.field] as MessageKey) : e.field}
                        </td>
                        <td className="px-3 py-2">{errorMessage(e.code, t)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : null}
          </div>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={close}>{t(done !== null ? 'common.close' : 'common.cancel')}</Button>
          {done !== null ? null : ok ? (
            <Button variant="primary" busy={busy} onClick={() => void run('commit')}>
              <Icon name="upload" />
              {t('import.submit', { count: report.rows })}
            </Button>
          ) : (
            <Button variant="primary" busy={busy} disabled={text === null} onClick={() => void run('validate')}>
              {t('import.check')}
            </Button>
          )}
        </div>
      </div>
    </Dialog>
  );
}
