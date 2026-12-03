/**
 * The project timeline (S1.5b; FRONTEND_COMPONENT_SPECIFICATION §2.8): phases with their tasks, then milestones,
 * on the Gantt. Dates change by dragging or through the dates dialog; the server still decides (D-3 planning
 * rights, the version check), and a refusal is shown in words. Dependency clashes are flagged, never fixed (D-4).
 */
import { $api, api } from '@northstar/api-client';
import { useI18n } from '@northstar/i18n';
import { EmptyState, ErrorState, Gantt, LoadingState, type GanttItem, type Zoom } from '@northstar/ui';
import { useQueryClient } from '@tanstack/react-query';
import { Link } from '@tanstack/react-router';
import { useState } from 'react';

import { problemMessage } from '../../app/forms';
import { ifMatch, type Project, type Task } from './shared';

const CLOSED = new Set(['done', 'cancelled']);

function byDates(a: Task, b: Task): number {
  return (a.start_date ?? a.due_date ?? '9999').localeCompare(b.start_date ?? b.due_date ?? '9999');
}

/** Rows: each phase (spanning its tasks) followed by its tasks, then tasks outside phases, then milestones. */
export function timelineItems(project: Project, tasks: readonly Task[], locale: string): GanttItem[] {
  const rows: GanttItem[] = [];
  const task = (x: Task): GanttItem => ({
    id: x.id,
    kind: 'task',
    title: x.title,
    start: x.start_date,
    end: x.due_date,
    done: x.status === 'done',
    muted: x.status === 'cancelled',
    dependsOn: x.depends_on,
    editable: x.can_plan && !CLOSED.has(x.status),
    detail: x.assignee_name || undefined,
  });
  for (const phase of project.phases) {
    const own = tasks.filter((x) => x.phase_id === phase.id).sort(byDates);
    const starts = own
      .map((x) => x.start_date ?? x.due_date)
      .filter((d): d is string => Boolean(d))
      .sort();
    const ends = own
      .map((x) => x.due_date ?? x.start_date)
      .filter((d): d is string => Boolean(d))
      .sort();
    rows.push({
      id: phase.id,
      kind: 'phase',
      title: locale === 'ar' ? phase.name_ar || phase.name_en : phase.name_en || phase.name_ar,
      start: starts[0],
      end: ends[ends.length - 1],
    });
    rows.push(...own.map(task));
  }
  const phased = new Set(project.phases.map((p) => p.id));
  rows.push(
    ...tasks
      .filter((x) => !x.phase_id || !phased.has(x.phase_id))
      .sort(byDates)
      .map(task),
  );
  rows.push(
    ...[...project.milestones]
      .sort((a, b) => a.due_date.localeCompare(b.due_date))
      .map((m): GanttItem => ({
        id: m.id,
        kind: 'milestone',
        title: m.title,
        end: m.due_date,
        done: m.done,
        editable: project.can_manage && !m.done,
      })),
  );
  return rows;
}

export function ProjectTimeline({ project }: { project: Project }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const [zoom, setZoom] = useState<Zoom>('week');
  const query = $api.useQuery('get', '/api/v1/tasks', { params: { query: { 'filter[project_id]': project.id } } });
  if (query.isPending) return <LoadingState />;
  if (query.isError)
    return (
      <ErrorState message={problemMessage(query.error, t('state.error.title'))} onRetry={() => void query.refetch()} />
    );
  const tasks = query.data;
  const byId = new Map(tasks.map((x) => [x.id, x]));
  const items = timelineItems(project, tasks, locale);
  if (!tasks.length && !project.milestones.length) {
    return <EmptyState title={t('timeline.empty.title')} body={t('timeline.empty.body')} />;
  }

  const reschedule = async (item: GanttItem, start: string, end: string) => {
    try {
      const current = byId.get(item.id);
      if (item.kind === 'task' && current) {
        await api.PATCH('/api/v1/tasks/{task_id}', {
          params: { path: { task_id: item.id }, header: ifMatch(current.version) },
          body: { start_date: start, due_date: end },
        });
      } else if (item.kind === 'milestone') {
        await api.PATCH('/api/v1/projects/{project_id}/milestones/{milestone_id}', {
          params: { path: { project_id: project.id, milestone_id: item.id } },
          body: { due_date: end },
        });
      }
    } catch (error) {
      throw new Error(problemMessage(error, t('gantt.announce.failed', { title: item.title })), { cause: error });
    } finally {
      await queryClient.invalidateQueries();
    }
  };

  return (
    <section aria-labelledby="timeline-heading" className="flex flex-col gap-3">
      <h2 id="timeline-heading" className="text-heading-sm font-semibold">
        {t('timeline.title')}
      </h2>
      <Gantt
        label={t('timeline.label', { project: project.name })}
        items={items}
        today={new Date().toISOString().slice(0, 10)}
        zoom={zoom}
        onZoomChange={setZoom}
        onReschedule={reschedule}
        renderTitle={(item) =>
          item.kind === 'task' ? (
            <Link
              to="/tasks/$taskId"
              params={{ taskId: item.id }}
              tabIndex={-1}
              className="font-medium text-brand-text"
            >
              <bdi>{item.title}</bdi>
            </Link>
          ) : (
            <bdi>{item.title}</bdi>
          )
        }
      />
    </section>
  );
}
