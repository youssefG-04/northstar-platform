/** S-22 Pipeline board (S1.3): stages as columns, opportunities as cards, guarded Won/Lost moves (L-4). */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n } from '@northstar/i18n';
import {
  Board,
  Button,
  Dialog,
  ErrorState,
  Icon,
  LoadingState,
  NoPermissionState,
  SelectField,
  TextField,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useNavigate } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { serverErrors, type ServerErrors } from '../clients/shared';
import {
  CloseDialog,
  CustomFieldInputs,
  FieldErrors,
  nameIn,
  OpportunityLink,
  toMajor,
  toMinor,
  type Opportunity,
} from './shared';

export function OpportunityDialog({
  opportunity,
  companyId,
  onClose,
}: {
  opportunity?: Opportunity;
  companyId?: string;
  onClose: (created?: string) => void;
}) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const companies = $api.useQuery(
    'get',
    '/api/v1/companies',
    { params: { query: { limit: 200 } } },
    { enabled: !opportunity && !companyId },
  );
  const [name, setName] = useState(opportunity?.name ?? '');
  const [company, setCompany] = useState(companyId ?? opportunity?.company.id ?? '');
  const [currency, setCurrency] = useState(opportunity?.currency ?? 'EGP');
  const [value, setValue] = useState(opportunity ? toMajor(opportunity.value_minor, opportunity.currency) : '');
  const [expected, setExpected] = useState(opportunity?.expected_close ?? '');
  const [custom, setCustom] = useState<Record<string, unknown>>(opportunity?.custom ?? {});
  const [errors, setErrors] = useState<ServerErrors>({ fields: {} });
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const minor = toMinor(value, currency);
    if (minor === null) {
      setErrors({ fields: { value_minor: t('crm.error.invalid_amount') } });
      return;
    }
    setBusy(true);
    try {
      const fields = { name, currency, value_minor: minor, expected_close: expected || null, custom };
      if (opportunity) {
        await api.PATCH('/api/v1/opportunities/{opportunity_id}', {
          params: { path: { opportunity_id: opportunity.id }, header: { 'If-Match': `"${opportunity.version}"` } },
          body: fields,
        });
        await queryClient.invalidateQueries();
        onClose();
      } else {
        const created = await api.POST('/api/v1/opportunities', { body: { ...fields, company_id: company } });
        await queryClient.invalidateQueries();
        onClose(created.data?.id);
      }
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
      title={t(opportunity ? 'opportunity.edit' : 'opportunity.new')}
    >
      <form noValidate onSubmit={(e) => void submit(e)} className="flex flex-col gap-4">
        <FieldErrors errors={errors} />
        <TextField
          id="opp-name"
          label={t('opportunity.field.name')}
          required
          dir="auto"
          value={name}
          error={errors.fields.name}
          onChange={(e) => setName(e.target.value)}
        />
        {!opportunity && !companyId ? (
          <SelectField
            id="opp-company"
            label={t('contact.field.company')}
            required
            value={company}
            options={[
              { value: '', label: '—' },
              ...(companies.data?.items ?? []).map((c) => ({ value: c.id, label: nameIn(c.name, locale) })),
            ]}
            onChange={(e) => setCompany(e.target.value)}
          />
        ) : null}
        <div className="flex gap-3">
          <TextField
            id="opp-value"
            className="flex-1"
            label={t('opportunity.field.value')}
            inputMode="decimal"
            dir="ltr"
            value={value}
            error={errors.fields.value_minor}
            onChange={(e) => setValue(e.target.value)}
          />
          <TextField
            id="opp-currency"
            className="w-28"
            label={t('opportunity.field.currency')}
            dir="ltr"
            maxLength={3}
            value={currency}
            error={errors.fields.currency}
            onChange={(e) => setCurrency(e.target.value.toUpperCase())}
          />
        </div>
        <TextField
          id="opp-close"
          type="date"
          label={t('opportunity.field.expectedClose')}
          value={expected}
          onChange={(e) => setExpected(e.target.value)}
        />
        <CustomFieldInputs entity="opportunities" values={custom} onChange={setCustom} errors={errors.fields} />
        <div className="flex justify-end gap-2">
          <Button onClick={() => onClose()}>{t('common.cancel')}</Button>
          <Button type="submit" variant="primary" busy={busy} disabled={!opportunity && !company}>
            {t('client.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function PipelinePage() {
  const { t, locale, money } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const pipelines = $api.useQuery('get', '/api/v1/crm/pipelines');
  const [pipelineId, setPipelineId] = useState('');
  const board = $api.useQuery('get', '/api/v1/pipeline/board', {
    params: { query: pipelineId ? { pipeline_id: pipelineId } : {} },
  });
  const [closing, setClosing] = useState<{
    opportunity: Opportunity;
    stage: { id: string; outcome: string; name: string };
  } | null>(null);
  const [creating, setCreating] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);

  const move = async (opportunity: Opportunity, stageId: string) => {
    const column = board.data?.columns.find((c) => c.stage.id === stageId);
    if (!column) return;
    if (column.stage.outcome !== 'open') {
      setClosing({
        opportunity,
        stage: { id: stageId, outcome: column.stage.outcome, name: nameIn(column.stage.name, locale) },
      });
      return;
    }
    setFailure(null);
    try {
      await api.POST('/api/v1/opportunities/{opportunity_id}/move-stage', {
        params: { path: { opportunity_id: opportunity.id }, header: { 'If-Match': `"${opportunity.version}"` } },
        body: { stage_id: stageId },
      });
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
    await queryClient.invalidateQueries();
  };

  const error: unknown = board.error;
  let content;
  if (board.isPending) content = <LoadingState label={t('pipeline.title')} />;
  else if (error instanceof ProblemError && error.status === 403)
    content = <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />;
  else if (board.isError || !board.data)
    content = (
      <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void board.refetch()} />
    );
  else {
    const columns = board.data.columns.map((c) => ({
      id: c.stage.id,
      title: nameIn(c.stage.name, locale),
      summary: (
        <>
          {t('pipeline.count', { count: c.count })}
          {Object.entries(c.total_minor).map(([currency, total]) => (
            <span key={currency} className="ns-tabular ms-2">
              {money(total, currency)}
            </span>
          ))}
        </>
      ),
      items: c.cards,
    }));
    content = (
      <Board
        label={t('pipeline.title')}
        columns={columns}
        getId={(o) => o.id}
        getTitle={(o) => o.name}
        canMove={(o) => o.can_edit && !o.frozen}
        onMove={(o, to) => void move(o, to)}
        renderCard={(o) => (
          <div className="flex flex-col gap-1">
            <OpportunityLink id={o.id} name={o.name} />
            <bdi className="text-sm text-ink-secondary">{nameIn(o.company.name, locale)}</bdi>
            <span className="flex flex-wrap justify-between gap-2 text-sm">
              <span className="ns-tabular font-medium">{money(o.value_minor, o.currency)}</span>
              {o.owner ? <bdi className="text-ink-muted">{o.owner.name}</bdi> : null}
            </span>
          </div>
        )}
      />
    );
  }
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('pipeline.title')}</h1>
        <div className="flex flex-wrap items-end gap-2">
          {(pipelines.data ?? []).length > 1 ? (
            <SelectField
              id="pipeline-select"
              label={t('pipeline.choose')}
              value={pipelineId || board.data?.pipeline_id || ''}
              options={(pipelines.data ?? [])
                .filter((p) => !p.archived)
                .map((p) => ({ value: p.id, label: nameIn({ en: p.name_en, ar: p.name_ar }, locale) }))}
              onChange={(e) => setPipelineId(e.target.value)}
            />
          ) : null}
          {can('crm.pipeline:manage') ? (
            <Button variant="primary" onClick={() => setCreating(true)}>
              <Icon name="plus" />
              {t('opportunity.new')}
            </Button>
          ) : null}
        </div>
      </div>
      <p className="mb-3 text-sm text-ink-secondary">{t('pipeline.hint')}</p>
      {failure ? (
        <p role="alert" className="mb-3 rounded-md border border-danger-border bg-danger-bg p-3 text-danger">
          {failure}
        </p>
      ) : null}
      {content}
      {closing ? (
        <CloseDialog opportunity={closing.opportunity} stage={closing.stage} onClose={() => setClosing(null)} />
      ) : null}
      {creating ? (
        <OpportunityDialog
          onClose={(created) => {
            setCreating(false);
            if (created) void navigate({ to: '/opportunities/$opportunityId', params: { opportunityId: created } });
          }}
        />
      ) : null}
    </>
  );
}
