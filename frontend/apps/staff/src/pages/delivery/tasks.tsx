/**
 * Tasks (S1.5a): one's work as a list or a board, the task page, and the new-task dialog. The server decides who
 * may assign (D-1, team-first), plan (D-3) and move work; "done" comes only from the quality approval (D-5), and a
 * task with open prerequisites cannot go to review (D-4).
 */
import { $api, api, ProblemError } from '@northstar/api-client';
import { useAuth } from '@northstar/auth';
import { useI18n, type MessageKey } from '@northstar/i18n';
import {
  Board,
  Button,
  DataGrid,
  Dialog,
  ErrorState,
  Icon,
  LoadingState,
  Menu,
  NoPermissionState,
  SelectField,
  TextAreaField,
  TextField,
} from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { getRouteApi, Link } from '@tanstack/react-router';
import { useState, type FormEvent } from 'react';

import { problemMessage } from '../../app/forms';
import { fieldErrors } from '../commercial/shared';
import { TaskTime } from '../time/task';
import { hours, ifMatch, NEXT, PRIORITIES, RecordState, TaskStatus, useStaff, type Task } from './shared';

export function TaskLink({ task }: { task: Pick<Task, 'id' | 'title'> }) {
  return (
    <Link to="/tasks/$taskId" params={{ taskId: task.id }} className="font-medium text-brand-text">
      <bdi>{task.title}</bdi>
    </Link>
  );
}

export async function moveTask(task: Task, status: string) {
  await api.POST('/api/v1/tasks/{task_id}/status', {
    params: { path: { task_id: task.id }, header: ifMatch(task.version) },
    body: { status: status as 'to_do' },
  });
}

export function TaskList({ tasks, status }: { tasks: Task[] | undefined; status: 'loading' | 'ready' | 'error' }) {
  const f = useI18n();
  const { t, date } = f;
  return (
    <DataGrid
      label={t('tasks.title')}
      rows={tasks}
      getRowId={(x) => x.id}
      status={status}
      empty={<p>{t('tasks.empty')}</p>}
      columns={[
        { id: 'title', header: t('tasks.task'), cell: (x) => <TaskLink task={x} /> },
        { id: 'project', header: t('tasks.project'), cell: (x) => <bdi>{x.project_name || t('tasks.noProject')}</bdi> },
        {
          id: 'assignee',
          header: t('tasks.assignee'),
          cell: (x) => <bdi>{x.assignee_name || t('tasks.unassigned')}</bdi>,
        },
        { id: 'due', header: t('tasks.due'), cell: (x) => (x.due_date ? date(x.due_date) : '') },
        { id: 'priority', header: t('tasks.priority'), cell: (x) => t(`task.priority.${x.priority}` as MessageKey) },
        { id: 'status', header: t('tasks.status'), cell: (x) => <TaskStatus status={x.status} /> },
        {
          id: 'estimate',
          header: t('tasks.estimate'),
          align: 'end',
          cell: (x) => (x.estimate_minutes ? <span className="ns-tabular">{hours(x.estimate_minutes, f)}</span> : ''),
        },
      ]}
    />
  );
}

interface TaskForm {
  title: string;
  description: string;
  assignee_id: string;
  start_date: string;
  due_date: string;
  estimate_hours: string;
  priority: string;
  phase_id: string;
}

export function NewTaskDialog({
  projectId,
  phases = [],
  people,
  onClose,
}: {
  projectId?: string;
  phases?: { id: string; name: string }[];
  people?: { id: string; name: string }[];
  onClose: () => void;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const staff = useStaff();
  const choices = people ?? staff.map((s) => ({ id: s.membership_id, name: s.name }));
  const [form, setForm] = useState<TaskForm>({
    title: '',
    description: '',
    assignee_id: '',
    start_date: '',
    due_date: '',
    estimate_hours: '',
    priority: 'medium',
    phase_id: '',
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    try {
      await api.POST('/api/v1/tasks', {
        body: {
          title: form.title,
          description: form.description,
          priority: form.priority as 'medium',
          estimate_minutes: Math.round(Number(form.estimate_hours || 0) * 60),
          ...(projectId ? { project_id: projectId } : {}),
          ...(form.phase_id ? { phase_id: form.phase_id } : {}),
          ...(form.assignee_id ? { assignee_id: form.assignee_id } : {}),
          ...(form.start_date ? { start_date: form.start_date } : {}),
          ...(form.due_date ? { due_date: form.due_date } : {}),
        },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('tasks.new')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        <TextField
          id="task-title"
          label={t('tasks.task')}
          value={form.title}
          error={errors.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
          required
        />
        <TextAreaField
          id="task-description"
          label={t('tasks.description')}
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="task-assignee"
            label={t('tasks.assignee')}
            value={form.assignee_id}
            error={errors.assignee_id}
            options={[
              { value: '', label: t('tasks.unassigned') },
              ...choices.map((p) => ({ value: p.id, label: p.name })),
            ]}
            onChange={(e) => setForm({ ...form, assignee_id: e.target.value })}
          />
          {phases.length ? (
            <SelectField
              id="task-phase"
              label={t('tasks.phase')}
              value={form.phase_id}
              options={[
                { value: '', label: t('tasks.noPhase') },
                ...phases.map((p) => ({ value: p.id, label: p.name })),
              ]}
              onChange={(e) => setForm({ ...form, phase_id: e.target.value })}
            />
          ) : null}
          <TextField
            id="task-start"
            type="date"
            label={t('tasks.start')}
            value={form.start_date}
            error={errors.start_date}
            onChange={(e) => setForm({ ...form, start_date: e.target.value })}
          />
          <TextField
            id="task-due"
            type="date"
            label={t('tasks.due')}
            value={form.due_date}
            error={errors.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })}
          />
          <TextField
            id="task-estimate"
            inputMode="decimal"
            label={t('tasks.estimateHours')}
            value={form.estimate_hours}
            error={errors.estimate_minutes}
            onChange={(e) => setForm({ ...form, estimate_hours: e.target.value })}
          />
          <SelectField
            id="task-priority"
            label={t('tasks.priority')}
            value={form.priority}
            options={PRIORITIES.map((p) => ({ value: p, label: t(`task.priority.${p}` as MessageKey) }))}
            onChange={(e) => setForm({ ...form, priority: e.target.value })}
          />
        </div>
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : null}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t('common.cancel')}</Button>
          <Button variant="primary" type="submit">
            {t('tasks.create')}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

function TaskBoard({ mine }: { mine: boolean }) {
  const f = useI18n();
  const { t, date } = f;
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const board = $api.useQuery('get', '/api/v1/tasks/board', { params: { query: { 'filter[mine]': mine } } });
  if (board.isPending) return <LoadingState label={t('tasks.board')} />;
  if (board.isError || !board.data)
    return (
      <ErrorState message={problemMessage(board.error, t('state.error.title'))} onRetry={() => void board.refetch()} />
    );
  const move = async (task: Task, status: string) => {
    setFailure(null);
    try {
      await moveTask(task, status);
    } catch (error) {
      setFailure(problemMessage(error, t('state.error.title')));
    }
    await queryClient.invalidateQueries();
  };
  return (
    <>
      {failure ? (
        <p role="alert" className="mb-3 text-danger">
          {failure}
        </p>
      ) : null}
      <Board
        label={t('tasks.board')}
        columns={board.data.map((c) => ({
          id: c.status,
          title: t(`task.status.${c.status}` as MessageKey),
          summary: t('tasks.count', { count: c.tasks.length }),
          items: c.tasks,
        }))}
        getId={(x) => x.id}
        getTitle={(x) => x.title}
        canMove={(x) => x.can_work && x.status !== 'done'}
        onMove={(x, to) => {
          if (to === x.status) return;
          if (!(NEXT[x.status] ?? []).includes(to)) {
            setFailure(t(to === 'done' ? 'tasks.doneByApproval' : 'tasks.cannotMove'));
            return;
          }
          void move(x, to);
        }}
        renderCard={(x) => (
          <div className="flex flex-col gap-1">
            <TaskLink task={x} />
            {x.project_name ? <bdi className="text-sm text-ink-secondary">{x.project_name}</bdi> : null}
            <span className="flex flex-wrap justify-between gap-2 text-sm text-ink-muted">
              <bdi>{x.assignee_name || t('tasks.unassigned')}</bdi>
              {x.due_date ? <span>{date(x.due_date)}</span> : null}
            </span>
          </div>
        )}
      />
    </>
  );
}

export function TasksPage() {
  const { t } = useI18n();
  const { can } = useAuth();
  const [view, setView] = useState<'list' | 'board'>('list');
  const [mine, setMine] = useState(!can('delivery.tasks:assign'));
  const [creating, setCreating] = useState(false);
  const list = $api.useQuery(
    'get',
    '/api/v1/tasks',
    { params: { query: { 'filter[mine]': mine } } },
    { enabled: view === 'list' },
  );
  const error: unknown = list.error;
  return (
    <>
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-heading-lg font-semibold">{t('tasks.title')}</h1>
        {can('delivery.tasks:assign') ? (
          <Button variant="primary" onClick={() => setCreating(true)}>
            <Icon name="plus" />
            {t('tasks.new')}
          </Button>
        ) : null}
      </header>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div role="tablist" aria-label={t('tasks.view')} className="flex gap-2">
          {(['list', 'board'] as const).map((key) => (
            <Button
              key={key}
              role="tab"
              aria-selected={view === key}
              variant={view === key ? 'primary' : 'secondary'}
              onClick={() => setView(key)}
            >
              {t(`tasks.view.${key}` as MessageKey)}
            </Button>
          ))}
        </div>
        <label htmlFor="tasks-mine" className="flex items-center gap-2">
          <input id="tasks-mine" type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} />
          {t('tasks.onlyMine')}
        </label>
      </div>
      <div role="tabpanel">
        {view === 'board' ? (
          <TaskBoard mine={mine} />
        ) : error instanceof ProblemError && error.status === 403 ? (
          <NoPermissionState whoCanGrant={t('clients.noPermission.who')} />
        ) : (
          <TaskList tasks={list.data} status={list.isPending ? 'loading' : list.isError ? 'error' : 'ready'} />
        )}
      </div>
      {creating ? <NewTaskDialog onClose={() => setCreating(false)} /> : null}
    </>
  );
}

function EditTaskDialog({ task, onClose }: { task: Task; onClose: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const staff = useStaff();
  const [form, setForm] = useState({
    title: task.title,
    description: task.description,
    assignee_id: task.assignee_id ?? '',
    start_date: task.start_date ?? '',
    due_date: task.due_date ?? '',
    estimate_hours: task.estimate_minutes ? String(task.estimate_minutes / 60) : '',
    priority: task.priority,
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [failure, setFailure] = useState<string | null>(null);
  const plan = task.can_plan;
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setFailure(null);
    const planning = {
      title: form.title,
      start_date: form.start_date || null,
      due_date: form.due_date || null,
      estimate_minutes: Math.round(Number(form.estimate_hours || 0) * 60),
      priority: form.priority as 'medium',
      ...(form.assignee_id !== (task.assignee_id ?? '') ? { assignee_id: form.assignee_id || null } : {}),
    };
    try {
      await api.PATCH('/api/v1/tasks/{task_id}', {
        params: { path: { task_id: task.id }, header: ifMatch(task.version) },
        body: { description: form.description, ...(plan ? planning : {}) },
      });
      await queryClient.invalidateQueries();
      onClose();
    } catch (error) {
      setErrors(fieldErrors(error, t));
      setFailure(problemMessage(error, t('state.error.title')));
    }
  };
  const people = staff.some((s) => s.membership_id === task.assignee_id)
    ? staff
    : [...(task.assignee_id ? [{ membership_id: task.assignee_id, name: task.assignee_name }] : []), ...staff];
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()} title={t('tasks.edit')}>
      <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4" noValidate>
        {!plan ? <p className="text-sm text-ink-muted">{t('tasks.planningBySupervisor')}</p> : null}
        <TextField
          id="edit-task-title"
          label={t('tasks.task')}
          value={form.title}
          disabled={!plan}
          error={errors.title}
          onChange={(e) => setForm({ ...form, title: e.target.value })}
        />
        <TextAreaField
          id="edit-task-description"
          label={t('tasks.description')}
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
        />
        <div className="grid gap-3 sm:grid-cols-2">
          <SelectField
            id="edit-task-assignee"
            label={t('tasks.assignee')}
            value={form.assignee_id}
            disabled={!plan || task.has_deliverables}
            hint={task.has_deliverables ? t('tasks.assigneeLocked') : undefined}
            error={errors.assignee_id}
            options={[
              { value: '', label: t('tasks.unassigned') },
              ...people.map((p) => ({ value: p.membership_id, label: p.name })),
            ]}
            onChange={(e) => setForm({ ...form, assignee_id: e.target.value })}
          />
          <SelectField
            id="edit-task-priority"
            label={t('tasks.priority')}
            value={form.priority}
            disabled={!plan}
            options={PRIORITIES.map((p) => ({ value: p, label: t(`task.priority.${p}` as MessageKey) }))}
            onChange={(e) => setForm({ ...form, priority: e.target.value })}
          />
          <TextField
            id="edit-task-start"
            type="date"
            label={t('tasks.start')}
            value={form.start_date}
            disabled={!plan}
            error={errors.start_date}
            onChange={(e) => setForm({ ...form, start_date: e.target.value })}
          />
          <TextField
            id="edit-task-due"
            type="date"
            label={t('tasks.due')}
            value={form.due_date}
            disabled={!plan}
            error={errors.due_date}
            onChange={(e) => setForm({ ...form, due_date: e.target.value })}
          />
          <TextField
            id="edit-task-estimate"
            inputMode="decimal"
            label={t('tasks.estimateHours')}
            value={form.estimate_hours}
            disabled={!plan}
            error={errors.estimate_minutes}
            onChange={(e) => setForm({ ...form, estimate_hours: e.target.value })}
          />
        </div>
        {failure ? (
          <p role="alert" className="text-danger">
            {failure}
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

function Dependencies({ task }: { task: Task }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [failure, setFailure] = useState<string | null>(null);
  const siblings = $api.useQuery(
    'get',
    '/api/v1/tasks',
    { params: { query: { 'filter[project_id]': task.project_id ?? '' } } },
    { enabled: Boolean(task.project_id) },
  );
  const byId = new Map((siblings.data ?? []).map((x) => [x.id, x]));
  const candidates = (siblings.data ?? []).filter((x) => x.id !== task.id && !task.depends_on.includes(x.id));
  const change = async (action: () => Promise<unknown>) => {
    setFailure(null);
    try {
      await action();
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(fieldErrors(error, t).depends_on ?? problemMessage(error, t('state.error.title')));
    }
  };
  if (!task.project_id) return null;
  return (
    <section aria-labelledby="task-dependencies" className="flex flex-col gap-2">
      <h2 id="task-dependencies" className="text-heading-sm font-semibold">
        {t('tasks.dependsOn')}
      </h2>
      {task.depends_on.length === 0 ? <p className="text-ink-muted">{t('tasks.noDependencies')}</p> : null}
      <ul className="flex flex-col gap-1">
        {task.depends_on.map((id) => {
          const other = byId.get(id);
          return (
            <li key={id} className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-2">
                {other ? <TaskLink task={other} /> : null}
                {other ? <TaskStatus status={other.status} /> : null}
              </span>
              {task.can_plan ? (
                <Button
                  compact
                  variant="ghost"
                  aria-label={t('tasks.removeDependency', { title: other?.title ?? '' })}
                  onClick={() =>
                    void change(() =>
                      api.DELETE('/api/v1/tasks/{task_id}/dependencies/{depends_on}', {
                        params: { path: { task_id: task.id, depends_on: id } },
                      }),
                    )
                  }
                >
                  <Icon name="close" />
                </Button>
              ) : null}
            </li>
          );
        })}
      </ul>
      {task.can_plan && candidates.length ? (
        <Menu
          label={t('tasks.addDependency')}
          trigger={
            <Button compact className="self-start">
              <Icon name="plus" />
              {t('tasks.addDependency')}
            </Button>
          }
          items={candidates.map((x) => ({
            key: x.id,
            label: <bdi>{x.title}</bdi>,
            onSelect: () =>
              void change(() =>
                api.POST('/api/v1/tasks/{task_id}/dependencies', {
                  params: { path: { task_id: task.id } },
                  body: { depends_on: x.id },
                }),
              ),
          }))}
        />
      ) : null}
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
    </section>
  );
}

const taskRoute = getRouteApi('/app/tasks/$taskId');

export function TaskPage() {
  const f = useI18n();
  const { t, date } = f;
  const { taskId } = taskRoute.useParams();
  const queryClient = useQueryClient();
  const query = $api.useQuery('get', '/api/v1/tasks/{task_id}', { params: { path: { task_id: taskId } } });
  const [editing, setEditing] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const task = query.data;
  const move = async (status: string) => {
    if (!task) return;
    setFailure(null);
    try {
      await moveTask(task, status);
      await queryClient.invalidateQueries();
    } catch (error) {
      setFailure(fieldErrors(error, t).status ?? problemMessage(error, t('state.error.title')));
    }
  };
  // Supervisors reopen finished work; otherwise whoever works on the task moves it.
  const allowed = task ? (task.status === 'done' ? task.can_plan : task.can_work) : false;
  const moves = task && allowed ? (NEXT[task.status] ?? []) : [];
  return (
    <RecordState query={query}>
      {task ? (
        <>
          <header className="mb-6 flex flex-wrap items-start justify-between gap-3">
            <div className="flex flex-col gap-1">
              {task.project_id ? (
                <Link
                  to="/projects/$projectId"
                  params={{ projectId: task.project_id }}
                  className="text-sm text-brand-text"
                >
                  <bdi>{task.project_name}</bdi>
                </Link>
              ) : null}
              <h1 className="text-heading-lg font-semibold">
                <bdi>{task.title}</bdi>
              </h1>
              <TaskStatus status={task.status} />
            </div>
            <div className="flex flex-wrap gap-2">
              {moves.map((s) => (
                <Button key={s} variant={s === 'in_review' ? 'primary' : 'secondary'} onClick={() => void move(s)}>
                  {t(`tasks.moveTo.${s}` as MessageKey)}
                </Button>
              ))}
              {task.can_work ? (
                <Button onClick={() => setEditing(true)}>
                  <Icon name="edit" />
                  {t('tasks.edit')}
                </Button>
              ) : null}
            </div>
          </header>
          {failure ? (
            <p role="alert" className="mb-4 text-danger">
              {failure}
            </p>
          ) : null}
          {task.status === 'in_review' ? (
            <p role="status" className="mb-4 rounded-md border border-line bg-subtle p-3">
              {t('tasks.waitingForQuality')}
            </p>
          ) : null}
          <dl className="mb-6 grid gap-4 sm:grid-cols-4">
            <div>
              <dt className="text-sm text-ink-muted">{t('tasks.assignee')}</dt>
              <dd>
                <bdi>{task.assignee_name || t('tasks.unassigned')}</bdi>
              </dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">{t('tasks.due')}</dt>
              <dd>{task.due_date ? date(task.due_date) : '—'}</dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">{t('tasks.priority')}</dt>
              <dd>{t(`task.priority.${task.priority}` as MessageKey)}</dd>
            </div>
            <div>
              <dt className="text-sm text-ink-muted">{t('tasks.estimate')}</dt>
              <dd className="ns-tabular">{task.estimate_minutes ? hours(task.estimate_minutes, f) : '—'}</dd>
            </div>
          </dl>
          {task.description ? (
            <p className="mb-6 whitespace-pre-line">
              <bdi>{task.description}</bdi>
            </p>
          ) : null}
          <TaskTime task={task} />
          <Dependencies task={task} />
          {editing ? <EditTaskDialog key={task.version} task={task} onClose={() => setEditing(false)} /> : null}
        </>
      ) : null}
    </RecordState>
  );
}
