/**
 * Campaigns (S1.5a, minimal; D-10): a client's campaigns with channels, flight dates, media budget and status. An
 * active campaign past its end date needs an extension reason, and is flagged until it ends.
 */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, DataGrid, Dialog, Icon, SelectField, StatusBadge, TextAreaField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { toMajor, toMinor } from '../pipeline/shared';
import { CampaignStatus, clientName, ifMatch, type Campaign } from './shared';

const STATUSES = ['planned', 'active', 'paused', 'ended'] as const;

function CampaignDialog({ campaign, onClose }: { campaign: Campaign | null; onClose: () => void }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const projects = $api.useQuery('get', '/api/v1/projects', { params: { query: {} } }, { enabled: !campaign });
  const clientProjects = (projects.data ?? []).filter((p) => p.company_id);
  const [form, setForm] = useState({
    project_id: campaign?.project_id ?? '',
    name: campaign?.name ?? '',
    channels: campaign?.channels.join(', ') ?? '',
    objective: campaign?.objective ?? '',
    start_date: campaign?.start_date ?? '',
    end_date: campaign?.end_date ?? '',
    status: campaign?.status ?? 'planned',
    budget: campaign ? toMajor(campaign.media_budget_minor, campaign.currency) : '',
    currency: campaign?.currency ?? 'EGP',
    extension_reason: campaign?.extension_reason ?? '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const project = clientProjects.find((p) => p.id === form.project_id);
  const overdue =
    form.status === 'active' && form.end_date !== '' && form.end_date < new Date().toISOString().slice(0, 10);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    const common = {
      name: form.name,
      channels: form.channels
        .split(/[,،]/)
        .map((c) => c.trim())
        .filter(Boolean),
      objective: form.objective,
      start_date: form.start_date,
      end_date: form.end_date,
      status: form.status as 'planned',
      media_budget_minor: toMinor(form.budget || '0', form.currency) ?? -1,
      extension_reason: form.extension_reason,
    };
    try {
      if (campaign) {
        await api.PATCH('/api/v1/campaigns/{campaign_id}', {
          params: { path: { campaign_id: campaign.id }, header: ifMatch(campaign.version) },
          body: common,
        });
      } else if (project?.company_id) {
        await api.POST('/api/v1/campaigns', {
          body: { ...common, company_id: project.company_id, project_id: project.id, currency: form.currency },
        });
      }
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t(campaign ? 'campaigns.edit' : 'campaigns.new')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        {!campaign ? (
          <SelectField
            id="campaign-project"
            label={t('campaigns.project')}
            hint={t('campaigns.projectHint')}
            value={form.project_id}
            error={errors.company_id ?? errors.project_id}
            options={[
              { value: '', label: t('campaigns.chooseProject') },
              ...clientProjects.map((p) => ({ value: p.id, label: `${p.name} · ${clientName(p, locale)}` })),
            ]}
            onChange={(e) => setForm({ ...form, project_id: e.target.value })}
          />
        ) : null}
        {!campaign && clientProjects.length === 0 && projects.data ? (
          <p className="text-sm text-ink-muted">{t('campaigns.noClientProjects')}</p>
        ) : null}
        {project ? <p className="text-sm text-ink-secondary">{clientName(project, locale)}</p> : null}
        <TextField
          id="campaign-name"
          label={t('campaigns.name')}
          value={form.name}
          error={errors.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          required
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="campaign-channels"
            label={t('campaigns.channels')}
            hint={t('campaigns.channelsHint')}
            value={form.channels}
            onChange={(e) => setForm({ ...form, channels: e.target.value })}
          />
          <TextField
            id="campaign-objective"
            label={t('campaigns.objective')}
            value={form.objective}
            onChange={(e) => setForm({ ...form, objective: e.target.value })}
          />
          <TextField
            id="campaign-start"
            type="date"
            label={t('campaigns.start')}
            value={form.start_date}
            error={errors.start_date}
            onChange={(e) => setForm({ ...form, start_date: e.target.value })}
          />
          <TextField
            id="campaign-end"
            type="date"
            label={t('campaigns.end')}
            value={form.end_date}
            error={errors.end_date}
            onChange={(e) => setForm({ ...form, end_date: e.target.value })}
          />
          <SelectField
            id="campaign-status"
            label={t('campaigns.status')}
            value={form.status}
            error={errors.status}
            options={STATUSES.map((s) => ({ value: s, label: t(`campaign.status.${s}` as MessageKey) }))}
            onChange={(e) => setForm({ ...form, status: e.target.value })}
          />
          <TextField
            id="campaign-budget"
            inputMode="decimal"
            label={t('campaigns.budget', { currency: form.currency })}
            value={form.budget}
            error={errors.media_budget_minor}
            onChange={(e) => setForm({ ...form, budget: e.target.value })}
          />
        </div>
        {overdue || form.extension_reason ? (
          <TextAreaField
            id="campaign-extension"
            label={t('campaigns.extensionReason')}
            hint={t('campaigns.extensionHint')}
            value={form.extension_reason}
            error={errors.extension_reason}
            required={overdue}
            onChange={(e) => setForm({ ...form, extension_reason: e.target.value })}
          />
        ) : null}
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit" disabled={!campaign && !form.project_id}>
            {t('common.save')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function CampaignsPage() {
  const { t, locale, date, money } = useI18n();
  const { can } = useAuth();
  const [editing, setEditing] = useState<Campaign | 'new' | null>(null);
  const query = $api.useQuery('get', '/api/v1/campaigns', { params: { query: {} } });
  const error: unknown = query.error;
  const manage = can('delivery.projects:manage');
  return (
    <>
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('campaigns.title')}</h1>
        {manage ? (
          <Button variant="primary" onClick={() => setEditing('new')}>
            <Icon name="plus" />
            {t('campaigns.new')}
          </Button>
        ) : null}
      </header>
      <DataGrid
        label={t('campaigns.title')}
        rows={query.data}
        getRowId={(c) => c.id}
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
        forbiddenWho={t('clients.noPermission.who')}
        empty={<p>{t('campaigns.empty')}</p>}
        columns={[
          {
            id: 'name',
            header: t('campaigns.name'),
            cell: (c) =>
              manage ? (
                <Button variant="ghost" compact className="font-medium text-brand-text" onClick={() => setEditing(c)}>
                  <bdi>{c.name}</bdi>
                </Button>
              ) : (
                <bdi>{c.name}</bdi>
              ),
          },
          { id: 'client', header: t('commercial.client'), cell: (c) => <bdi>{clientName(c, locale)}</bdi> },
          {
            id: 'channels',
            header: t('campaigns.channels'),
            cell: (c) => <bdi>{c.channels.join(locale === 'ar' ? '، ' : ', ')}</bdi>,
          },
          { id: 'flight', header: t('campaigns.flight'), cell: (c) => `${date(c.start_date)} – ${date(c.end_date)}` },
          {
            id: 'status',
            header: t('campaigns.status'),
            cell: (c) => (
              <span className="flex flex-wrap items-center gap-2">
                <CampaignStatus status={c.status} />
                {c.overdue ? <StatusBadge tone="warning" label={t('campaigns.overdue')} /> : null}
              </span>
            ),
          },
          {
            id: 'budget',
            header: t('campaigns.mediaBudget'),
            align: 'end',
            cell: (c) => <span className="ns-tabular">{money(c.media_budget_minor, c.currency)}</span>,
          },
        ]}
      />
      {editing ? (
        <CampaignDialog
          key={editing === 'new' ? 'new' : editing.id}
          campaign={editing === 'new' ? null : editing}
          onClose={() => setEditing(null)}
        />
      ) : null}
    </>
  );
}
