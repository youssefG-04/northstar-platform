"""What downstream contexts (resourcing) may know about delivery work, without reaching its persistence: a task's
assignee, project, manager, client and job role; which tasks a person may see; and which projects a person manages
or serves as account manager (for the P and C scopes of timesheets)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date

from django.db.models import Count, Q, QuerySet

from contexts.iam.policy import Actor, scope_filter

from ..domain.rules import OPEN_TASK
from ..infrastructure.models import ClientReview, Milestone, Project, ProjectMember, Risk, Task
from ..policies import PROJECTS_READ, TASKS_READ

RUNNING = ("planning", "active", "on_hold")
LOGGABLE = ("to_do", "in_progress", "in_review", "done")  # backlog has nobody yet; cancelled work takes no time


@dataclass(frozen=True)
class TaskFacts:
    id: uuid.UUID
    title: str
    status: str
    assignee_id: uuid.UUID | None
    job_role_id: uuid.UUID | None
    project_id: uuid.UUID | None
    project_name: str
    project_number: str
    project_manager_id: uuid.UUID | None
    project_billable: bool
    company_id: uuid.UUID | None
    agreement_id: uuid.UUID | None


def _facts(rows: Iterable[Task]) -> dict[uuid.UUID, TaskFacts]:
    out = {}
    for t in rows:
        p = t.project
        out[t.id] = TaskFacts(
            t.id, t.title, t.status, t.assignee_id, t.job_role_id, t.project_id, p.name if p else "",
            p.number if p else "", p.manager_id if p else None, bool(p and p.billable), p.company_id if p else None,
            p.agreement_id if p else None,
        )  # fmt: skip
    return out


def task_facts(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, TaskFacts]:
    wanted = set(ids)
    if not wanted:
        return {}
    return _facts(Task.objects.filter(id__in=wanted).select_related("project"))


def visible_tasks(actor: Actor, ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """The tasks among `ids` the actor may see (task scope, or assigned to them)."""
    scoped = scope_filter(actor, TASKS_READ, Task)
    rows = Task.objects.filter(id__in=set(ids))
    if scoped:  # an empty Q is organization-wide (A); OR-ing it would narrow it to "mine"
        rows = rows.filter(scoped | Q(assignee_id=actor.membership_id))
    return set(rows.values_list("id", flat=True))


def open_tasks_of(membership_id: uuid.UUID, limit: int = 200) -> list[TaskFacts]:
    """One's open assigned tasks, to add as timesheet lines."""
    rows = (
        Task.objects.filter(assignee_id=membership_id, status__in=("to_do", "in_progress", "in_review"))
        .select_related("project")
        .order_by("due_date", "title")[:limit]
    )
    return list(_facts(rows).values())


def managed_projects(membership_id: uuid.UUID) -> QuerySet[Project, uuid.UUID]:
    """The ids of the projects a person manages (a subquery)."""
    return Project.objects.filter(manager_id=membership_id).values_list("id", flat=True)


def client_projects(membership_id: uuid.UUID) -> QuerySet[Project, uuid.UUID]:
    """The ids of the projects of the client accounts a person manages (a subquery)."""
    return Project.objects.filter(company__account_manager_id=membership_id).values_list("id", flat=True)


# the resource schedule (S1.6b) --------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProjectRef:
    id: uuid.UUID
    number: str
    name: str
    status: str
    manager_id: uuid.UUID
    company_id: uuid.UUID | None


def _refs(rows: Iterable[Project]) -> list[ProjectRef]:
    return [ProjectRef(p.id, p.number, p.name, p.status, p.manager_id, p.company_id) for p in rows]


def project_refs(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, ProjectRef]:
    return {r.id: r for r in _refs(Project.objects.filter(id__in=set(ids)))}


def open_projects(actor: Actor, *, managed_only: bool = False) -> list[ProjectRef]:
    """The projects still running that the actor may see, for planning work on them."""
    rows = Project.objects.filter(scope_filter(actor, PROJECTS_READ, Project), status__in=RUNNING)
    if managed_only:
        rows = rows.filter(manager_id=actor.membership_id)
    return _refs(rows.order_by("name"))


def own_projects(membership_id: uuid.UUID) -> list[ProjectRef]:
    """The running projects a person manages or works on."""
    teams = ProjectMember.objects.filter(membership_id=membership_id).values("project_id")
    rows = Project.objects.filter(Q(manager_id=membership_id) | Q(id__in=teams), status__in=RUNNING)
    return _refs(rows.order_by("name"))


def team_of(project_ids: Iterable[uuid.UUID] | QuerySet[Project, uuid.UUID]) -> set[uuid.UUID]:
    """The managers and members of these projects."""
    projects = Project.objects.filter(id__in=project_ids)
    members = ProjectMember.objects.filter(project__in=projects).values_list("membership_id", flat=True)
    return {*projects.values_list("manager_id", flat=True), *members}


# billing (S1.7) -----------------------------------------------------------------------------------------------


def agreement_projects(agreement_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[uuid.UUID, str]]:
    """The projects done under these agreements: project -> (agreement, project name)."""
    rows = Project.objects.filter(agreement_id__in=set(agreement_ids)).values_list("id", "agreement_id", "name")
    return {project: (agreement, name) for project, agreement, name in rows if agreement}


def managed_agreements(membership_id: uuid.UUID) -> "QuerySet[Project, uuid.UUID | None]":
    """The agreements behind the projects a person manages (a subquery)."""
    rows = Project.objects.filter(manager_id=membership_id, agreement__isnull=False)
    return rows.values_list("agreement_id", flat=True)


# analytics (S1.10) ----------------------------------------------------------------------------------------------


def unit_projects(unit_ids: Iterable[uuid.UUID]) -> QuerySet[Project, uuid.UUID]:
    """The ids of the projects owned by these units (a subquery), for the T and D scopes of analytics."""
    return Project.objects.filter(owning_unit_id__in=set(unit_ids)).values_list("id", flat=True)


def project_names(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """Number and name of each project, for rows other contexts show."""
    rows = Project.objects.filter(id__in=set(ids)).values_list("id", "number", "name")
    return {key: (number, name) for key, number, name in rows}


def project_managers(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    """Who manages each project, for the people analytics alerts."""
    return dict(Project.objects.filter(id__in=set(ids)).values_list("id", "manager_id"))


@dataclass(frozen=True)
class WorkWaiting:
    overdue: int  # open tasks past their due date
    in_review: int  # tasks waiting for the quality approval (D-5)
    client_reviews: int  # deliverables waiting for the client's decision in the portal


def work_waiting(actor: Actor, today: date) -> WorkWaiting:
    """What waits in the work the person may read (role homes, FR-ANA-05)."""
    tasks = Task.objects.filter(scope_filter(actor, TASKS_READ, Task))
    projects = Project.objects.filter(scope_filter(actor, PROJECTS_READ, Project))
    return WorkWaiting(
        overdue=tasks.filter(status__in=OPEN_TASK, due_date__lt=today).count(),
        in_review=tasks.filter(status="in_review").count(),
        client_reviews=ClientReview.objects.filter(status="open", deliverable__project__in=projects).count(),
    )


@dataclass(frozen=True)
class ProjectSignals:
    """What the deadline-risk automation weighs for one project under way (FR-AUT-01): counted facts, no forecast."""

    id: uuid.UUID
    number: str
    name: str
    manager_id: uuid.UUID
    due_date: date
    open_tasks: int
    overdue_tasks: int  # open, past their own due date
    late_milestones: int  # not done, past their due date
    high_risks: int  # open risks of high severity


def deadline_signals(today: date) -> list[ProjectSignals]:
    """Projects in planning or under way (on hold is paused on purpose), with what is late in each."""
    late = Q(tasks__status__in=OPEN_TASK, tasks__due_date__lt=today)
    rows = Project.objects.filter(status__in=("planning", "active")).annotate(
        open_n=Count("tasks", filter=Q(tasks__status__in=OPEN_TASK), distinct=True),
        overdue_n=Count("tasks", filter=late, distinct=True),
    )
    milestones = dict(
        Milestone.objects.filter(done=False, due_date__lt=today).order_by().values_list("project_id")
        .annotate(n=Count("id"))
    )  # fmt: skip
    risks = dict(
        Risk.objects.filter(closed=False, severity="high").order_by().values_list("project_id").annotate(n=Count("id"))
    )
    return [
        ProjectSignals(p.id, p.number, p.name, p.manager_id, p.due_date, p.open_n, p.overdue_n,
                       milestones.get(p.id, 0), risks.get(p.id, 0))
        for p in rows.order_by("number")
    ]  # fmt: skip
