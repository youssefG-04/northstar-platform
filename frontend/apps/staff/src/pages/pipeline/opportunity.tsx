/** S-23 Opportunity (S1.3): details, stage control (L-4), frozen state (L-5), activities. */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { Button, ErrorState, Icon, LoadingState, NoPermissionState, SelectField, StatusBadge } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link } from '@tanstack/react-router';
import { useState, type ReactNode } from 'react';

import { problemMessage } from '../../app/forms';
import { OpportunityCommercial } from '../commercial/proposals';
import { OpportunityDialog } from './board';
import { ActivitiesPanel, CloseDialog, CustomFieldValues, nameIn, OUTCOME_TONE, type Opportunity } from './shared';

const route = getRouteApi('/app/opportunities/$opportunityId');

function Item({ label, children }: { label: string; children: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-sm text-ink-muted">{label}</dt>
      <dd className="text-ink">{children || <span className="text-ink-muted">{t('client.notSet')}</span>}</dd>
    </div>
  );
}

function StageControl({ opportunity }: { opportunity: Opportunity }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const pipelines = $api.useQuery('get', '/api/v1/crm/pipelines');
  const stages =
    (pipelines.data ?? []).find((p) => p.id === opportunity.pipeline_id)?.stages.filter((s) => !s.archived) ?? [];
  const [closing, setClosing] = useState<{ id: string; outcome: string; name: string } | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const change = async (stageId: string) => {
    const stage = stages.find((s) => s.id === stageId);
    if (!stage || stage.id === opportunity.stage.id) return;
    const name = nameIn({ en: stage.name_en, ar: stage.name_ar }, locale);
    if (stage.outcome !== 'open') {
      setClosing({ id: stage.id, outcome: stage.outcome, name });
      return;
    }
    try {
      await api.POST('/api/v1/opportunities/{opportunity_id}/move-stage', {
        params: { path: { opportunity_id: opportunity.id }, header: { 'If-Match': `"${opportunity.version}"` } },
        body: { stage_id: stage.id },
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <>
      <SelectField
        id="opportunity-stage"
        label={t('opportunity.field.stage')}
        className="max-w-xs"
        value={opportunity.stage.id}
        disabled={!opportunity.can_edit || opportunity.frozen}
        options={stages.map((s) => ({
          value: s.id,
          label: `${nameIn({ en: s.name_en, ar: s.name_ar }, locale)} (${s.probability}%)`,
        }))}
        onChange={(e) => void change(e.target.value)}
      />
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      {closing ? <CloseDialog opportunity={opportunity} stage={closing} onClose={() => setClosing(null)} /> : null}
    </>
  );
}

export function OpportunityPage() {
  const { t, locale, money, date } = useI18n();
  const { opportunityId } = route.useParams();
  const [editing, setEditing] = useState(false);
  const query = $api.useQuery('get', '/api/v1/opportunities/{opportunity_id}', {
    params: { path: { opportunity_id: opportunityId } },
  });
  const back = (
    <Link to="/pipeline" className="mb-4 inline-flex items-center gap-2 text-brand-text">
      <Icon name="back" />
      {t('pipeline.title')}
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
        <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />
      </>
    );
  if (query.isError || !query.data)
    return (
      <>
        {back}
        <ErrorState message={problemMessage(error, t('state.error.title'))} onRetry={() => void query.refetch()} />
      </>
    );
  const o = query.data;
  return (
    <>
      {back}
      <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-heading-lg font-semibold">
              <bdi>{o.name}</bdi>
            </h1>
            <StatusBadge tone={OUTCOME_TONE[o.stage.outcome] ?? 'info'} label={nameIn(o.stage.name, locale)} />
          </div>
          <Link to="/clients/$companyId" params={{ companyId: o.company.id }} className="text-brand-text">
            <bdi>{nameIn(o.company.name, locale)}</bdi>
          </Link>
        </div>
        {o.can_edit ? (
          <Button onClick={() => setEditing(true)}>
            <Icon name="edit" />
            {t('client.edit')}
          </Button>
        ) : null}
      </header>
      {o.frozen ? (
        <p role="status" className="mb-4 rounded-md border border-info-border bg-info-bg p-3 text-info">
          {t('opportunity.frozen')}
        </p>
      ) : null}
      <div className="flex flex-col gap-6">
        <section
          aria-labelledby="opp-details"
          className="flex flex-col gap-4 rounded-lg border border-line bg-surface p-5"
        >
          <h2 id="opp-details" className="text-heading-sm font-semibold">
            {t('client.details')}
          </h2>
          <StageControl opportunity={o} />
          <dl className="grid gap-4 sm:grid-cols-2">
            <Item label={t('opportunity.field.value')}>
              <span className="ns-tabular">{money(o.value_minor, o.currency)}</span>
            </Item>
            <Item label={t('opportunity.field.probability')}>
              <span className="ns-tabular">{o.probability}%</span>
            </Item>
            <Item label={t('opportunity.field.expectedClose')}>{o.expected_close ? date(o.expected_close) : null}</Item>
            <Item label={t('opportunity.field.closedOn')}>{o.actual_close ? date(o.actual_close) : null}</Item>
            <Item label={t('client.field.owner')}>{o.owner ? <bdi>{o.owner.name}</bdi> : null}</Item>
            {o.lost_reason ? (
              <Item label={t('pipeline.close.reason')}>
                <bdi className="whitespace-pre-line">{o.lost_reason}</bdi>
              </Item>
            ) : null}
            <CustomFieldValues entity="opportunities" values={o.custom} />
          </dl>
        </section>
        <OpportunityCommercial opportunityId={o.id} outcome={o.stage.outcome} frozen={o.frozen} />
        <ActivitiesPanel links={{ opportunity_id: o.id }} canAdd={o.can_edit} />
      </div>
      {editing ? <OpportunityDialog opportunity={o} onClose={() => setEditing(false)} /> : null}
    </>
  );
}
