/**
 * Projects (S1.5a): the list, a new project (from a template; billable projects need the client's approved
 * agreement, L-11), and the project page: overview with milestones and risks (D-9), tasks, team, budget by role,
 * deliverables, and closing (L-12, which names what is still open). S1.5b adds the timeline (Gantt).
 */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import { Button, DataGrid, Dialog, EmptyState, Icon, SelectField, TextAreaField, TextField } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link, useNavigate } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { DeliverablesSection } from './deliverables';
import { clientName, hours, ifMatch, ProjectStatus, RecordState, useMe, useStaff, type Project } from './shared';
import { NewTaskDialog, TaskList } from './tasks';
import { ProjectTimeline } from './timeline';

const STATUSES = ['planning', 'active', 'on_hold', 'closed'] as const;

function today() {
  return new Date().toISOString().slice(0, 10);
}

function NewProjectDialog({ onClose }: { onClose: () => void }) {
  const { t, locale } = useI18n();
  const { can } = useAuth();
  const navigate = useNavigate();
  const me = useMe();
  const staff = useStaff();
  const templates = $api.useQuery('get', '/api/v1/project-templates');
  const agreements = $api.useQuery(
    'get',
    '/api/v1/agreements',
    { params: { query: {} } },
    { enabled: can('commercial.contracts:read') },
  );
  const usable = (agreements.data ?? []).filter((a) => a.status === 'approved' || a.status === 'active');
  const [form, setForm] = useState({
    name: '',
    agreement_id: '',
    template_id: '',
    manager_id: '',
    start_date: today(),
    due_date: '',
    description: '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const agreement = usable.find((a) => a.id === form.agreement_id);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      const { data } = await api.POST('/api/v1/projects', {
        body: {
          name: form.name,
          start_date: form.start_date,
          description: form.description,
          ...(agreement ? { agreement_id: agreement.id, company_id: agreement.company_id, billable: true } : {}),
          ...(form.template_id ? { template_id: form.template_id } : {}),
          ...(form.manager_id ? { manager_id: form.manager_id } : {}),
          ...(form.due_date ? { due_date: form.due_date } : {}),
        },
      });
      onClose();
      if (data) void navigate({ to: '/projects/$projectId', params: { projectId: data.id } });
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const managers = staff.filter((s) => s.manages_projects);
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('projects.new')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <TextField
          id="project-name"
          label={t('projects.name')}
          value={form.name}
          error={errors.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          required
        />
        <SelectField
          id="project-agreement"
          label={t('projects.agreement')}
          hint={t('projects.agreementHint')}
          value={form.agreement_id}
          error={errors.agreement_id ?? errors.company_id}
          options={[
            { value: '', label: t('projects.internal') },
            ...usable.map((a) => ({
              value: a.id,
              label: `${a.number} · ${a.name} · ${clientName(a, locale)}`,
            })),
          ]}
          onChange={(e) => setForm({ ...form, agreement_id: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="project-template"
            label={t('projects.template')}
            value={form.template_id}
            error={errors.template_id}
            options={[
              { value: '', label: t('projects.noTemplate') },
              ...(templates.data ?? [])
                .filter((x) => !x.archived)
                .map((x) => ({
                  value: x.id,
                  label: locale === 'ar' ? x.name_ar || x.name_en : x.name_en || x.name_ar,
                })),
            ]}
            onChange={(e) => setForm({ ...form, template_id: e.target.value })}
          />
          <SelectField
            id="project-manager"
            label={t('projects.manager')}
            value={form.manager_id}
            error={errors.manager_id}
            options={[
              { value: '', label: t('projects.managerMe') },
              ...managers.filter((s) => s.membership_id !== me).map((s) => ({ value: s.membership_id, label: s.name })),
            ]}
            onChange={(e) => setForm({ ...form, manager_id: e.target.value })}
          />
          <TextField
            id="project-start"
            type="date"
            label={t('projects.start')}
            value={form.start_date}
            error={errors.start_date}
            onChange={(e) => setForm({ ...form, start_date: e.target.value })}
          />
          <TextField
            id="project-due"
            type="date"
            label={t('projects.due')}
            hint={t('projects.dueHint')}
            value={form.due_date}
            error={errors.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })}
          />
        </div>
        <TextAreaField
          id="project-description"
          label={t('projects.description')}
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('projects.create')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

export function ProjectsPage() {
  const { t, locale, date } = useI18n();
  const { can } = useAuth();
  const [status, setStatus] = useState('');
  const [creating, setCreating] = useState(false);
  const query = $api.useQuery('get', '/api/v1/projects', {
    params: { query: status ? { 'filter[status]': status } : {} },
  });
  const error: unknown = query.error;
  return (
    <>
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('projects.title')}</h1>
        {can('delivery.projects:manage') ? (
          <Button variant="primary" onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('projects.new')}
          </Button>
        ) : null}
      </header>
      <div className="mb-4 max-w-56">
        <SelectField
          id="projects-status"
          label={t('projects.status')}
          value={status}
          options={[
            { value: '', label: t('projects.allOpen') },
            ...STATUSES.map((s) => ({ value: s, label: t(`project.status.${s}` as MessageKey) })),
          ]}
          onChange={(e) => setStatus(e.target.value)}
        />
      </div>
      <DataGrid
        label={t('projects.title')}
        rows={query.data}
        getRowId={(p) => p.id}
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
        empty={<p>{t('projects.empty')}</p>}
        columns={[
          {
            id: 'number',
            header: t('commercial.number'),
            cell: (p) => (
              <Link to="/projects/$projectId" params={{ projectId: p.id }} className="font-medium text-brand-text">
                <bdi className="ns-code">{p.number}</bdi>
              </Link>
            ),
          },
          { id: 'name', header: t('projects.name'), cell: (p) => <bdi>{p.name}</bdi> },
          {
            id: 'client',
            header: t('commercial.client'),
            cell: (p) => <bdi>{clientName(p, locale) || t('projects.internal')}</bdi>,
          },
          { id: 'manager', header: t('projects.manager'), cell: (p) => <bdi>{p.manager_name}</bdi> },
          { id: 'status', header: t('projects.status'), cell: (p) => <ProjectStatus status={p.status} /> },
          { id: 'due', header: t('projects.due'), cell: (p) => date(p.due_date) },
          {
            id: 'progress',
            header: t('projects.progress'),
            align: 'end',
            cell: (p) => (
              <span className="ns-tabular">
                {t('projects.tasksDone', { done: p.done_tasks, total: p.done_tasks + p.open_tasks })}
              </span>
            ),
          },
        ]}
      />
      {creating ? <NewProjectDialog onClose={() => setCreating(false)} /> : null}
    </>
  );
}

// the project page ------------------------------------------------------------------------------------------

function useSave() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const run = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      setErrors({});
      await queryClient.invalidateQueries();
      return true;
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
      return false;
    }
  };
  return { run, errors, failure };
}

function Failure({ message }: { message: string | null }) {
  return message ? (
    <p role="alert" className="text-danger">
      {message}
    </p>
  ) : null;
}

function EditProjectDialog({ project, onClose }: { project: Project; onClose: () => void }) {
  const { t } = useI18n();
  const staff = useStaff();
  const { run, errors, failure } = useSave();
  const [form, setForm] = useState({
    name: project.name,
    description: project.description,
    start_date: project.start_date,
    due_date: project.due_date,
    status: project.status,
    manager_id: project.manager_id,
  });
  const managers = staff.filter((s) => s.manages_projects || s.membership_id === project.manager_id);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    const ok = await run(() =>
      api.PATCH('/api/v1/projects/{project_id}', {
        params: { path: { project_id: project.id }, header: ifMatch(project.version) },
        body: {
          name: form.name,
          description: form.description,
          start_date: form.start_date,
          due_date: form.due_date,
          status: form.status as 'active',
          ...(form.manager_id !== project.manager_id ? { manager_id: form.manager_id } : {}),
        },
      }),
    );
    if (ok) onClose();
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('projects.edit')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <TextField
          id="edit-project-name"
          label={t('projects.name')}
          value={form.name}
          error={errors.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <TextField
            id="edit-project-start"
            type="date"
            label={t('projects.start')}
            value={form.start_date}
            error={errors.start_date}
            onChange={(e) => setForm({ ...form, start_date: e.target.value })}
          />
          <TextField
            id="edit-project-due"
            type="date"
            label={t('projects.due')}
            value={form.due_date}
            error={errors.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })}
          />
          <SelectField
            id="edit-project-status"
            label={t('projects.status')}
            value={form.status}
            options={(['planning', 'active', 'on_hold'] as const).map((s) => ({
              value: s,
              label: t(`project.status.${s}` as MessageKey),
            }))}
            onChange={(e) => setForm({ ...form, status: e.target.value })}
          />
          <SelectField
            id="edit-project-manager"
            label={t('projects.manager')}
            value={form.manager_id}
            error={errors.manager_id}
            options={managers.map((s) => ({ value: s.membership_id, label: s.name }))}
            onChange={(e) => setForm({ ...form, manager_id: e.target.value })}
          />
        </div>
        <TextAreaField
          id="edit-project-description"
          label={t('projects.description')}
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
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

function Milestones({ project }: { project: Project }) {
  const { t, date } = useI18n();
  const { run, errors, failure } = useSave();
  const [form, setForm] = useState({ title: '', due_date: '' });
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const ok = await run(() =>
      api.POST('/api/v1/projects/{project_id}/milestones', {
        params: { path: { project_id: project.id } },
        body: form,
      }),
    );
    if (ok) setForm({ title: '', due_date: '' });
  };
  return (
    <section aria-labelledby="milestones-heading" className="flex flex-col gap-3">
      <h2 id="milestones-heading" className="text-heading-sm font-semibold">
        {t('projects.milestones')}
      </h2>
      {project.milestones.length === 0 ? <p className="text-ink-muted">{t('projects.noMilestones')}</p> : null}
      <ul className="flex flex-col gap-2">
        {project.milestones.map((m) => (
          <li key={m.id} className="flex items-center gap-3">
            <input
              id={`milestone-${m.id}`}
              type="checkbox"
              checked={m.done}
              disabled={!project.can_manage}
              onChange={(e) =>
                void run(() =>
                  api.PATCH('/api/v1/projects/{project_id}/milestones/{milestone_id}', {
                    params: { path: { project_id: project.id, milestone_id: m.id } },
                    body: { done: e.target.checked },
                  }),
                )
              }
            />
            <label htmlFor={`milestone-${m.id}`} className={m.done ? 'text-ink-muted line-through' : ''}>
              <bdi>{m.title}</bdi> · {date(m.due_date)}
            </label>
          </li>
        ))}
      </ul>
      {project.can_manage ? (
        <form onSubmit={(e) => void add(e)} className="flex flex-wrap items-end gap-3" noValidate>
          <TextField
            id="milestone-title"
            label={t('projects.milestone')}
            value={form.title}
            error={errors.title}
            onChange={(e) => setForm({ ...form, title: e.target.value })}
          />
          <TextField
            id="milestone-due"
            type="date"
            label={t('projects.due')}
            value={form.due_date}
            error={errors.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })}
          />
          <Button type="submit">{t('projects.addMilestone')}</Button>
        </form>
      ) : null}
      <Failure message={failure} />
    </section>
  );
}

function Risks({ project }: { project: Project }) {
  const { t } = useI18n();
  const { run, errors, failure } = useSave();
  const [form, setForm] = useState({ title: '', severity: 'medium', mitigation: '', owner_id: project.manager_id });
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const ok = await run(() =>
      api.POST('/api/v1/projects/{project_id}/risks', {
        params: { path: { project_id: project.id } },
        body: { ...form, severity: form.severity as 'medium' },
      }),
    );
    if (ok) setForm({ ...form, title: '', mitigation: '' });
  };
  return (
    <section aria-labelledby="risks-heading" className="flex flex-col gap-3">
      <h2 id="risks-heading" className="text-heading-sm font-semibold">
        {t('projects.risks')}
      </h2>
      {project.risks.length === 0 ? <p className="text-ink-muted">{t('projects.noRisks')}</p> : null}
      <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
        {project.risks.map((r) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <span className="flex flex-col">
              <span className={r.closed ? 'text-ink-muted line-through' : 'font-medium'}>
                <bdi>{r.title}</bdi>
              </span>
              <span className="text-sm text-ink-secondary">
                {t(`risk.severity.${r.severity}` as MessageKey)} · <bdi>{r.owner_name}</bdi>
                {r.mitigation ? (
                  <>
                    {' '}
                    · <bdi>{r.mitigation}</bdi>
                  </>
                ) : null}
              </span>
            </span>
            {project.can_manage && !r.closed ? (
              <Button
                compact
                onClick={() =>
                  void run(() =>
                    api.PATCH('/api/v1/projects/{project_id}/risks/{risk_id}', {
                      params: { path: { project_id: project.id, risk_id: r.id } },
                      body: { closed: true },
                    }),
                  )
                }
              >
                {t('projects.closeRisk')}
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      {project.can_manage ? (
        <form onSubmit={(e) => void add(e)} className="grid gap-3 sm:grid-cols-4" noValidate>
          <TextField
            id="risk-title"
            label={t('projects.risk')}
            value={form.title}
            error={errors.title}
            onChange={(e) => setForm({ ...form, title: e.target.value })}
          />
          <SelectField
            id="risk-severity"
            label={t('projects.severity')}
            value={form.severity}
            options={(['low', 'medium', 'high'] as const).map((s) => ({
              value: s,
              label: t(`risk.severity.${s}` as MessageKey),
            }))}
            onChange={(e) => setForm({ ...form, severity: e.target.value })}
          />
          <SelectField
            id="risk-owner"
            label={t('projects.riskOwner')}
            hint={t('projects.riskOwnerHint')}
            value={form.owner_id}
            error={errors.owner_id}
            options={project.members.map((m) => ({ value: m.membership_id, label: m.name }))}
            onChange={(e) => setForm({ ...form, owner_id: e.target.value })}
          />
          <TextField
            id="risk-mitigation"
            label={t('projects.mitigation')}
            value={form.mitigation}
            onChange={(e) => setForm({ ...form, mitigation: e.target.value })}
          />
          <Button type="submit" className="sm:col-span-4 sm:justify-self-end">
            {t('projects.addRisk')}
          </Button>
        </form>
      ) : null}
      <Failure message={failure} />
    </section>
  );
}

function Team({ project }: { project: Project }) {
  const { t } = useI18n();
  const staff = useStaff();
  const { run, errors, failure } = useSave();
  const [form, setForm] = useState({ membership_id: '', responsibility: '' });
  const candidates = staff.filter((s) => !project.members.some((m) => m.membership_id === s.membership_id));
  const add = async (event: FormEvent) => {
    event.preventDefault();
    const ok = await run(() =>
      api.POST('/api/v1/projects/{project_id}/members', { params: { path: { project_id: project.id } }, body: form }),
    );
    if (ok) setForm({ membership_id: '', responsibility: '' });
  };
  return (
    <section aria-labelledby="team-heading" className="flex flex-col gap-3">
      <h2 id="team-heading" className="text-heading-sm font-semibold">
        {t('projects.team')}
      </h2>
      <ul className="divide-y divide-line rounded-lg border border-line bg-surface px-4">
        {project.members.map((m) => (
          <li key={m.membership_id} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <span>
              <bdi className="font-medium">{m.name}</bdi>
              {m.responsibility ? (
                <span className="text-ink-secondary">
                  {' '}
                  · <bdi>{m.responsibility}</bdi>
                </span>
              ) : null}
            </span>
            {project.can_manage && m.membership_id !== project.manager_id ? (
              <Button
                compact
                variant="ghost"
                aria-label={t('projects.removeMember', { name: m.name })}
                onClick={() =>
                  void run(() =>
                    api.DELETE('/api/v1/projects/{project_id}/members/{membership_id}', {
                      params: { path: { project_id: project.id, membership_id: m.membership_id } },
                    }),
                  )
                }
              >
                <Icon name="close" />
              </Button>
            ) : null}
          </li>
        ))}
      </ul>
      {project.can_manage ? (
        <form onSubmit={(e) => void add(e)} className="flex flex-wrap items-end gap-3" noValidate>
          <SelectField
            id="member-person"
            label={t('projects.person')}
            value={form.membership_id}
            error={errors.membership_id}
            options={[
              { value: '', label: t('projects.choosePerson') },
              ...candidates.map((s) => ({ value: s.membership_id, label: s.name })),
            ]}
            onChange={(e) => setForm({ ...form, membership_id: e.target.value })}
          />
          <TextField
            id="member-responsibility"
            label={t('projects.responsibility')}
            value={form.responsibility}
            onChange={(e) => setForm({ ...form, responsibility: e.target.value })}
          />
          <Button type="submit" disabled={!form.membership_id}>
            {t('projects.addMember')}
          </Button>
        </form>
      ) : null}
      <Failure message={failure ?? errors.membership_id ?? null} />
    </section>
  );
}

function Budget({ project }: { project: Project }) {
  const f = useI18n();
  const { t, locale, money } = f;
  const { can } = useAuth();
  const roles = $api.useQuery('get', '/api/v1/commercial/job-roles', {}, { enabled: can('catalogue:read') });
  const { run, failure } = useSave();
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(project.budget.map((b) => [b.job_role_id, String(b.minutes / 60)])),
  );
  const byRole = new Map(project.budget.map((b) => [b.job_role_id, b]));
  const shown = (roles.data ?? []).filter((r) => !r.archived || byRole.has(r.id));
  const save = async (event: FormEvent) => {
    event.preventDefault();
    await run(() =>
      api.PUT('/api/v1/projects/{project_id}/budget', {
        params: { path: { project_id: project.id } },
        body: {
          lines: Object.entries(draft)
            .filter(([, v]) => v.trim())
            .map(([job_role_id, v]) => ({ job_role_id, minutes: Math.round(Number(v) * 60) })),
        },
      }),
    );
  };
  if (!shown.length) return <EmptyState title={t('projects.noRoles')} body={t('projects.noRolesBody')} />;
  return (
    <form onSubmit={(e) => void save(e)} className="flex flex-col gap-3" noValidate aria-labelledby="budget-heading">
      <h2 id="budget-heading" className="text-heading-sm font-semibold">
        {t('projects.budget')}
      </h2>
      <p className="text-sm text-ink-muted">{t('projects.budgetHelp')}</p>
      <table className="w-full text-start">
        <thead>
          <tr className="text-sm text-ink-muted">
            <th className="py-2 text-start font-medium">{t('projects.role')}</th>
            <th className="py-2 text-start font-medium">{t('projects.budgetHours')}</th>
            <th className="py-2 text-end font-medium">{t('projects.planned')}</th>
            <th className="py-2 text-end font-medium">{t('projects.cost')}</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((r) => {
            const line = byRole.get(r.id);
            const name = locale === 'ar' ? r.name_ar || r.name_en : r.name_en || r.name_ar;
            return (
              <tr key={r.id} className="border-t border-line">
                <td className="py-2">
                  <bdi>{name}</bdi>
                </td>
                <td className="py-2">
                  <TextField
                    id={`budget-${r.id}`}
                    label={t('projects.budgetFor', { role: name })}
                    className="[&_label]:sr-only"
                    inputMode="decimal"
                    value={draft[r.id] ?? ''}
                    disabled={!project.can_manage}
                    onChange={(e) => setDraft({ ...draft, [r.id]: e.target.value })}
                  />
                </td>
                <td className="ns-tabular py-2 text-end">{hours(line?.planned_minutes ?? 0, f)}</td>
                <td className="ns-tabular py-2 text-end">
                  {line?.cost_minor !== null && line?.cost_minor !== undefined ? money(line.cost_minor, 'EGP') : '—'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <Failure message={failure} />
      {project.can_manage ? (
        <Button type="submit" variant="primary" className="self-end">
          {t('common.save')}
        </Button>
      ) : null}
    </form>
  );
}

function ProjectTasks({ project }: { project: Project }) {
  const { t, locale } = useI18n();
  const { can } = useAuth();
  const [creating, setCreating] = useState(false);
  const query = $api.useQuery('get', '/api/v1/tasks', { params: { query: { 'filter[project_id]': project.id } } });
  const open = project.status !== 'closed' && project.status !== 'cancelled';
  return (
    <section aria-labelledby="project-tasks" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="project-tasks" className="text-heading-sm font-semibold">
          {t('tasks.title')}
        </h2>
        {open && (project.can_manage || can('delivery.tasks:assign')) ? (
          <Button onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('tasks.new')}
          </Button>
        ) : null}
      </div>
      <TaskList tasks={query.data} status={query.isPending ? 'loading' : query.isError ? 'error' : 'ready'} />
      {creating ? (
        <NewTaskDialog
          projectId={project.id}
          phases={project.phases.map((p) => ({ id: p.id, name: locale === 'ar' ? p.name_ar || p.name_en : p.name_en }))}
          people={project.members.map((m) => ({ id: m.membership_id, name: m.name }))}
          onClose={() => setCreating(false)}
        />
      ) : null}
    </section>
  );
}

const TABS = ['overview', 'tasks', 'timeline', 'team', 'budget', 'deliverables'] as const;
const route = getRouteApi('/app/projects/$projectId');

export function ProjectPage() {
  const f = useI18n();
  const { t, locale, date } = f;
  const { projectId } = route.useParams();
  const queryClient = useQueryClient();
  const query = $api.useQuery('get', '/api/v1/projects/{project_id}', { params: { path: { project_id: projectId } } });
  const [tab, setTab] = useState<(typeof TABS)[number]>('overview');
  const [editing, setEditing] = useState(false);
  const [blocking, setBlocking] = useState<string | null>(null);
  const p = query.data;
  const close = async () => {
    if (!p) return;
    setBlocking(null);
    try {
      await api.POST('/api/v1/projects/{project_id}/close', {
        params: { path: { project_id: p.id }, header: ifMatch(p.version) },
      });
      await queryClient.invalidateQueries();
    } catch (error) {
      const open = (error as { body?: { blocking?: Record<string, number> } }).body?.blocking;
      setBlocking(
        open
          ? t('projects.cannotClose', {
              tasks: open.open_tasks ?? 0,
              deliverables: open.unapproved_deliverables ?? 0,
              milestones: open.open_milestones ?? 0,
            })
          : problemMessage(error, t('state.error.title')),
      );
    }
  };
  const closed = p?.status === 'closed' || p?.status === 'cancelled';
  return (
    <RecordState query={query}>
      {p ? (
        <>
          <header className="mb-4 flex flex-wrap items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              <span className="text-sm text-ink-muted">
                <bdi className="ns-code">{p.number}</bdi>
                {p.company_id ? (
                  <>
                    {' '}
                    · <bdi>{clientName(p, locale)}</bdi>
                  </>
                ) : null}
                {p.billable ? <> · {t('projects.billable')}</> : null}
              </span>
              <h1 className="text-heading-lg font-semibold">
                <bdi>{p.name}</bdi>
              </h1>
              <span className="flex flex-wrap items-center gap-2 text-ink-secondary">
                <ProjectStatus status={p.status} />
                {t('projects.managedBy', { name: p.manager_name })} · {date(p.start_date)} – {date(p.due_date)}
              </span>
            </div>
            {p.can_manage && !closed ? (
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => setEditing(true)}>
                  <Icon name="edit" />
                  {t('projects.edit')}
                </Button>
                <Button onClick={() => void close()}>
                  <Icon name="checkCircle" />
                  {t('projects.close')}
                </Button>
              </div>
            ) : null}
          </header>
          {blocking ? (
            <p role="alert" className="mb-4 rounded-md border border-danger p-3 text-danger">
              {blocking}
            </p>
          ) : null}
          <div role="tablist" aria-label={t('projects.sections')} className="mb-4 flex flex-wrap gap-2">
            {TABS.map((key) => (
              <Button
                key={key}
                role="tab"
                aria-selected={tab === key}
                variant={tab === key ? 'primary' : 'secondary'}
                onClick={() => setTab(key)}
              >
                {t(`project.tab.${key}` as MessageKey)}
              </Button>
            ))}
          </div>
          <div role="tabpanel" className="flex flex-col gap-8">
            {tab === 'overview' ? (
              <>
                <p className="text-ink-secondary">
                  {t('projects.tasksDone', { done: p.done_tasks, total: p.done_tasks + p.open_tasks })}
                </p>
                {p.description ? (
                  <p className="whitespace-pre-line">
                    <bdi>{p.description}</bdi>
                  </p>
                ) : null}
                <Milestones project={p} />
                <Risks project={p} />
              </>
            ) : null}
            {tab === 'tasks' ? <ProjectTasks project={p} /> : null}
            {tab === 'timeline' ? <ProjectTimeline project={p} /> : null}
            {tab === 'team' ? <Team project={p} /> : null}
            {tab === 'budget' ? <Budget key={p.version} project={p} /> : null}
            {tab === 'deliverables' ? <DeliverablesSection project={p} /> : null}
          </div>
          {editing ? <EditProjectDialog key={p.version} project={p} onClose={() => setEditing(false)} /> : null}
        </>
      ) : null}
    </RecordState>
  );
}
