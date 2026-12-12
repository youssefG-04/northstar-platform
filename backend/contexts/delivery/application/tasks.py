"""Tasks (FR-DEL-02; D-1 to D-5).

- D-1 team-first assignment: organization-wide assigners; the project's manager for the project's members; else
  only people placed below a unit the assigner leads (never oneself).
- D-2 a task with a deliverable keeps its assignee and project (delivery history).
- D-3 planning (assignee, dates, estimate, priority) changes only by a responsible supervisor: the project's
  manager, a leader above the assignee, or an organization-wide assigner. Refusals have no side effects.
- D-4 dependencies stay within one project, never loop, and a task finishes only after what it depends on.
- D-5 "done" is reached only through a quality approval by someone other than the assignee (approvals engine).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from django.db import IntegrityError, transaction

from contexts.approvals.application import engine as approvals
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.rules import (
    OPEN_TASK,
    PRIORITIES,
    AssignmentFacts,
    RuleError,
    check_transition,
    creates_cycle,
    may_assign,
    open_prerequisites,
)
from ..infrastructure.models import Deliverable, Project, ProjectMember, Task, TaskDependency, TaskSkill
from ..policies import PROJECTS_MANAGE, TASKS_ASSIGN, TASKS_READ, TASKS_WORK
from .projects import invalid, manages

QUALITY_REQUEST = "task_quality"
# D-3: what plans the work (the legacy list: assignee, project, title, due, priority, estimate, required skills)
PLANNING = ("assignee_id", "title", "start_date", "due_date", "estimate_minutes", "priority", "job_role_id",
            "required_skill_ids")  # fmt: skip


def _led_units(actor: Actor) -> frozenset[uuid.UUID]:
    return org.subtree_ids(org.led_units(actor.membership_id))


def _home(person: uuid.UUID | None) -> uuid.UUID | None:
    return org.home_units([person]).get(person) if person else None


def supervises(actor: Actor, task: Task) -> bool:
    """D-3/D-5: the project's manager, a leader above the assignee, or an organization-wide assigner."""
    if "A" in actor.scopes(TASKS_ASSIGN):
        return True
    if task.project_id and Project.objects.filter(id=task.project_id, manager_id=actor.membership_id).exists():
        return True
    if not actor.scopes(TASKS_ASSIGN):
        return False
    home = _home(task.assignee_id)
    return bool(home and home in _led_units(actor) and task.assignee_id != actor.membership_id)


def _check_assignment(actor: Actor, project: Project | None, assignee: uuid.UUID) -> None:
    """D-1: refused without side effects; the assignee must also be active staff."""
    if assignee not in directory.active_staff([assignee]):
        raise invalid(("assignee_id", "invalid_member"))
    home = _home(assignee)
    facts = AssignmentFacts(
        organization_wide="A" in actor.scopes(TASKS_ASSIGN),
        is_project_manager=bool(project and project.manager_id == actor.membership_id),
        assignee_is_project_member=bool(
            project and ProjectMember.objects.filter(project=project, membership_id=assignee).exists()
        ),
        assignee_in_led_units=bool(actor.scopes(TASKS_ASSIGN)) and bool(home and home in _led_units(actor)),
        assigner_is_assignee=assignee == actor.membership_id,
    )
    if not may_assign(facts):
        raise Problem("policy.forbidden", "Assign work within your team, or to members of a project you manage.",
                      extra={"rule": "D-1"})  # fmt: skip


@dataclass(frozen=True)
class StaffRef:
    membership_id: uuid.UUID
    name: str
    manages_projects: bool  # may be a project's manager (D-9)


def staffing(actor: Actor) -> list[StaffRef]:
    """Candidates for project teams and assignment: everyone for those who staff projects or assign organization-wide;
    otherwise oneself and the people of the units one leads. Assignment itself is checked by D-1."""
    if actor.scopes(PROJECTS_MANAGE) or "A" in actor.scopes(TASKS_ASSIGN):
        ids = directory.all_active_staff()
    else:
        ids = directory.active_staff({actor.membership_id, *org.members_of(_led_units(actor))})
    names = directory.members(ids)
    managers = directory.holders_of_permission(PROJECTS_MANAGE, ids)
    rows = [StaffRef(i, names[i].name if i in names else "", i in managers) for i in ids]
    return sorted(rows, key=lambda r: r.name.casefold())


# views -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskView:
    id: uuid.UUID
    project_id: uuid.UUID | None
    project_name: str
    phase_id: uuid.UUID | None
    title: str
    description: str
    assignee_id: uuid.UUID | None
    assignee_name: str
    job_role_id: uuid.UUID | None
    start_date: date | None
    due_date: date | None
    estimate_minutes: int
    priority: str
    status: str
    depends_on: list[uuid.UUID]
    required_skill_ids: list[uuid.UUID]
    has_deliverables: bool
    version: int
    completed_at: datetime | None
    can_plan: bool
    can_work: bool


def _views(actor: Actor, rows: Sequence[Task]) -> list[TaskView]:
    ids = [t.id for t in rows]
    deps: dict[uuid.UUID, list[uuid.UUID]] = {}
    for task_id, other in TaskDependency.objects.filter(task_id__in=ids).values_list("task_id", "depends_on_id"):
        deps.setdefault(task_id, []).append(other)
    skills: dict[uuid.UUID, list[uuid.UUID]] = {}
    for task_id, skill in TaskSkill.objects.filter(task_id__in=ids).values_list("task_id", "skill_id"):
        skills.setdefault(task_id, []).append(skill)
    with_deliverables = set(Deliverable.objects.filter(task_id__in=ids).values_list("task_id", flat=True))
    people = directory.members([t.assignee_id for t in rows])
    project_names = dict(Project.objects.filter(id__in={t.project_id for t in rows}).values_list("id", "name"))
    managed = set(Project.objects.filter(id__in={t.project_id for t in rows}, manager_id=actor.membership_id)
                  .values_list("id", flat=True))  # fmt: skip
    org_wide = "A" in actor.scopes(TASKS_ASSIGN)
    led = _led_units(actor) if actor.scopes(TASKS_ASSIGN) else frozenset()
    homes = org.home_units([t.assignee_id for t in rows])
    out = []
    for t in rows:
        plan = (
            org_wide
            or t.project_id in managed
            or (t.assignee_id is not None and homes.get(t.assignee_id) in led and t.assignee_id != actor.membership_id)
        )
        work = (t.assignee_id == actor.membership_id and bool(actor.scopes(TASKS_WORK))) or plan
        out.append(TaskView(
            t.id, t.project_id, project_names.get(t.project_id, "") if t.project_id else "", t.phase_id, t.title,
            t.description, t.assignee_id, people[t.assignee_id].name if t.assignee_id in people else "",
            t.job_role_id, t.start_date, t.due_date, t.estimate_minutes, t.priority, t.status,
            deps.get(t.id, []), skills.get(t.id, []), t.id in with_deliverables, t.version, t.completed_at,
            bool(plan), bool(work),
        ))  # fmt: skip
    return out


def _readable(actor: Actor) -> Any:
    return Task.objects.filter(scope_filter(actor, TASKS_READ, Task))


def list_tasks(actor: Actor, *, project_id: uuid.UUID | None = None, mine: bool = False, status: str = "",
               q: str = "") -> list[TaskView]:  # fmt: skip
    rows = _readable(actor)
    if project_id:
        rows = rows.filter(project_id=project_id)
    if mine:
        rows = rows.filter(assignee_id=actor.membership_id)
    if status:
        rows = rows.filter(status=status)
    if q.strip():
        rows = rows.filter(title__icontains=q.strip())
    return _views(actor, list(rows.order_by("due_date", "position", "created_at")[:500]))


def get_task(actor: Actor, task_id: uuid.UUID) -> TaskView:
    row = _readable(actor).filter(id=task_id).first()
    if row is None:
        raise Problem("not_found")
    return _views(actor, [row])[0]


def _locked(actor: Actor, task_id: uuid.UUID, lock: int | None) -> Task:
    row: Task | None = _readable(actor).select_for_update(of=("self",)).filter(id=task_id).first()
    if row is None:
        raise Problem("not_found")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != row.version:
        raise Problem("conflict.version_mismatch", extra={"current_version": row.version})
    return row


# create and edit ---------------------------------------------------------------------------------------------


def _skills(data: Mapping[str, Any]) -> list[uuid.UUID] | None:
    if "required_skill_ids" not in data:
        return None
    try:
        return list(dict.fromkeys(uuid.UUID(str(s)) for s in data["required_skill_ids"] or []))
    except ValueError:
        raise invalid(("required_skill_ids", "invalid")) from None


def _apply_fields(task: Task, data: Mapping[str, Any]) -> None:
    if "title" in data:
        title = str(data["title"] or "").strip()[:300]
        if not title:
            raise invalid(("title", "required"))
        task.title = title
    if "description" in data:
        task.description = str(data["description"] or "")[:10_000]
    for name in ("start_date", "due_date"):
        if name in data:
            try:
                setattr(task, name, date.fromisoformat(str(data[name])) if data[name] else None)
            except ValueError:
                raise invalid((name, "invalid_date")) from None
    if task.start_date and task.due_date and task.due_date < task.start_date:
        raise invalid(("due_date", "ends_before_start"))
    if "estimate_minutes" in data:
        minutes = int(data["estimate_minutes"] or 0)
        if not 0 <= minutes <= 1_000_000:
            raise invalid(("estimate_minutes", "invalid"))
        task.estimate_minutes = minutes
    if "priority" in data:
        if data["priority"] not in PRIORITIES:
            raise invalid(("priority", "invalid_choice"))
        task.priority = data["priority"]
    if "job_role_id" in data:
        task.job_role_id = uuid.UUID(str(data["job_role_id"])) if data["job_role_id"] else None


def _save_skills(task: Task, skills: list[uuid.UUID] | None) -> None:
    if skills is None:
        return
    TaskSkill.objects.filter(task=task).delete()
    try:
        with transaction.atomic():
            TaskSkill.objects.bulk_create([TaskSkill(task=task, skill_id=s) for s in skills])
    except IntegrityError:
        raise invalid(("required_skill_ids", "unknown_skill")) from None


def create_task(actor: Actor, data: Mapping[str, Any]) -> TaskView:
    project = None
    if data.get("project_id"):
        from .projects import _readable as projects

        project = projects(actor).filter(id=data["project_id"]).first()
        if project is None:
            raise Problem("not_found")
        if project.status in ("closed", "cancelled"):
            raise Problem("state.invalid_transition", "A closed project takes no new tasks.")
        if not (manages(actor, project) or actor.scopes(TASKS_ASSIGN)):
            raise Problem("policy.forbidden")
    task = Task(project=project, created_by_id=actor.membership_id, status="backlog")
    if data.get("phase_id") and project:
        if not project.phases.filter(id=data["phase_id"]).exists():
            raise invalid(("phase_id", "invalid_choice"))
        task.phase_id = uuid.UUID(str(data["phase_id"]))
    _apply_fields(task, {"title": data.get("title"), **{k: v for k, v in data.items() if k != "title"}})
    assignee = uuid.UUID(str(data["assignee_id"])) if data.get("assignee_id") else None
    if assignee:
        _check_assignment(actor, project, assignee)
        task.assignee_id, task.assigned_by_id, task.team_id, task.status = (
            assignee, actor.membership_id, _home(assignee), "to_do",
        )  # fmt: skip
    task.save(force_insert=True)
    _save_skills(task, _skills(data))
    audit.record("delivery.task.created", "task", task.id,
                 {"project_id": str(project.id) if project else "", "assignee_id": str(assignee or "")},
                 actor_id=actor.identity_id)  # fmt: skip
    if assignee:
        outbox.emit("delivery.task_assigned", {"task_id": str(task.id), "assignee_id": str(assignee)})
    return get_task(actor, task.id)


def update_task(actor: Actor, task_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> TaskView:
    task = _locked(actor, task_id, lock)
    planning = [name for name in PLANNING if name in data]
    if planning and not supervises(actor, task):
        raise Problem("policy.forbidden", "Only the project's manager or the assignee's leader plans this task.",
                      extra={"rule": "D-3"})  # fmt: skip
    if not planning and not (supervises(actor, task) or task.assignee_id == actor.membership_id):
        raise Problem("policy.forbidden")
    has_deliverable = Deliverable.objects.filter(task=task).exists()
    if "assignee_id" in data:
        new = uuid.UUID(str(data["assignee_id"])) if data["assignee_id"] else None
        if new != task.assignee_id:
            if has_deliverable:
                raise invalid(("assignee_id", "task_has_deliverables"))  # D-2
            if new is None:
                if task.status not in ("backlog", "to_do"):
                    raise invalid(("assignee_id", "task_started"))
                task.assignee_id, task.team_id, task.status = None, None, "backlog"
            else:
                project = Project.objects.filter(id=task.project_id).first() if task.project_id else None
                _check_assignment(actor, project, new)
                task.assignee_id, task.assigned_by_id, task.team_id = new, actor.membership_id, _home(new)
                if task.status == "backlog":
                    task.status = "to_do"
                outbox.emit("delivery.task_assigned", {"task_id": str(task.id), "assignee_id": str(new)})
    _apply_fields(task, data)
    skills = _skills(data)
    task.version += 1
    task.save()
    _save_skills(task, skills)
    audit.record("delivery.task.updated", "task", task.id, {"fields": sorted(data)}, actor_id=actor.identity_id)
    return get_task(actor, task.id)


# status, quality approval (D-4, D-5) -----------------------------------------------------------------------------


def _prerequisites_done(task: Task) -> list[uuid.UUID]:
    needed = list(TaskDependency.objects.filter(task=task).values_list("depends_on_id", flat=True))
    statuses = dict(Task.objects.filter(id__in=needed).values_list("id", "status"))
    return open_prerequisites(statuses, needed)


def set_status(actor: Actor, task_id: uuid.UUID, status: str, *, lock: int | None) -> TaskView:
    """Work moves the task along; "done" is reached only through the quality approval (D-5)."""
    task = _locked(actor, task_id, lock)
    own = task.assignee_id == actor.membership_id and bool(actor.scopes(TASKS_WORK))
    boss = supervises(actor, task)
    if not (own or boss):
        raise Problem("policy.forbidden")
    if task.status == "done" and not boss:
        raise Problem("policy.forbidden", "A supervisor reopens finished work.")
    try:
        check_transition(task.status, status)
    except RuleError as exc:
        raise invalid(("status", str(exc))) from None
    if status == "in_review":
        waiting = _prerequisites_done(task)
        if waiting:
            raise invalid(("status", "prerequisites_open"))  # D-4
    if task.status == "in_review":
        approvals.cancel(QUALITY_REQUEST, task.id)
    task.status = status
    task.completed_at = None
    task.version += 1
    task.save()
    if status == "in_review":
        approvals.submit(
            QUALITY_REQUEST, task.id, version=task.version, requester=actor.membership_id,
            summary=f"Quality review: {task.title}", summary_ar=f"مراجعة الجودة: {task.title}",
            excluded=[task.assignee_id] if task.assignee_id else [],
        )  # fmt: skip
    audit.record("delivery.task.status", "task", task.id, {"status": status}, actor_id=actor.identity_id)
    outbox.emit("delivery.task_status_changed", {"task_id": str(task.id), "status": status})
    return get_task(actor, task.id)


def on_quality_decided(actor: Actor, task_id: uuid.UUID, decision: str, comment: str) -> None:
    """D-5: approved work is done (if what it depends on still is); returned work goes back in progress."""
    task = Task.objects.select_for_update().get(id=task_id)
    if task.status != "in_review":
        raise Problem("state.invalid_transition", "This task is no longer in review.")
    if decision == "approve":
        if _prerequisites_done(task):
            raise invalid(("status", "prerequisites_open"))  # D-4, checked again at the decision
        task.status, task.completed_at = "done", clock.now()
    else:
        task.status = "in_progress"
    task.version += 1
    task.save()
    audit.record(f"delivery.task.{'done' if decision == 'approve' else 'returned'}", "task", task.id,
                 {"comment": comment}, actor_id=actor.identity_id)  # fmt: skip


def quality_approver(actor: Actor, task_id: uuid.UUID) -> bool:
    task = Task.objects.filter(id=task_id).first()
    return task is not None and supervises(actor, task) and task.assignee_id != actor.membership_id


def task_version(task_id: uuid.UUID) -> int | None:
    return Task.objects.filter(id=task_id).values_list("version", flat=True).first()


# dependencies (D-4) ------------------------------------------------------------------------------------------


def add_dependency(actor: Actor, task_id: uuid.UUID, depends_on: uuid.UUID) -> TaskView:
    task = _readable(actor).select_for_update(of=("self",)).filter(id=task_id).first()
    other = _readable(actor).filter(id=depends_on).first()
    if task is None or other is None:
        raise Problem("not_found")
    if not supervises(actor, task):
        raise Problem("policy.forbidden", "Only the project's manager or the assignee's leader plans this task.",
                      extra={"rule": "D-4"})  # fmt: skip
    if task.project_id is None or task.project_id != other.project_id:
        raise invalid(("depends_on", "different_project"))
    edges: dict[uuid.UUID, list[uuid.UUID]] = {}
    for a, b in TaskDependency.objects.filter(task__project_id=task.project_id).values_list("task_id", "depends_on_id"):
        edges.setdefault(a, []).append(b)
    if creates_cycle(task.id, other.id, edges):
        raise invalid(("depends_on", "dependency_cycle"))
    TaskDependency.objects.get_or_create(task=task, depends_on=other)
    task.version += 1
    task.save(update_fields=["version"])
    audit.record("delivery.dependency.added", "task", task.id, {"depends_on": str(other.id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_task(actor, task.id)


def remove_dependency(actor: Actor, task_id: uuid.UUID, depends_on: uuid.UUID) -> TaskView:
    task = _readable(actor).select_for_update(of=("self",)).filter(id=task_id).first()
    if task is None:
        raise Problem("not_found")
    if not supervises(actor, task):
        raise Problem("policy.forbidden")
    removed, _ = TaskDependency.objects.filter(task=task, depends_on_id=depends_on).delete()
    task.version += 1
    task.save(update_fields=["version"])
    if removed:
        audit.record("delivery.dependency.removed", "task", task.id, {"depends_on": str(depends_on)},
                     actor_id=actor.identity_id)  # fmt: skip
    return get_task(actor, task.id)


@dataclass(frozen=True)
class BoardColumn:
    status: str
    tasks: list[TaskView]


def board(actor: Actor, *, project_id: uuid.UUID | None, mine: bool) -> list[BoardColumn]:
    rows = list_tasks(actor, project_id=project_id, mine=mine)
    return [BoardColumn(status, [t for t in rows if t.status == status]) for status in (*OPEN_TASK, "done")]
