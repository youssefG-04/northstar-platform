"""What downstream contexts (resourcing) may know about delivery work, without reaching its persistence: a task's
assignee, project, manager, client and job role; which tasks a person may see; and which projects a person manages
or serves as account manager (for the P and C scopes of timesheets)."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from django.db.models import Q, QuerySet

from contexts.iam.policy import Actor, scope_filter

from ..infrastructure.models import Project, Task
from ..policies import TASKS_READ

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
