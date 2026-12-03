"""The delivery calendar (S1.5b): task deadlines, milestones and campaign periods in a date range.

Each kind stays within the reader's reach: tasks by the task scope, milestones and campaigns by the project scope.
"Only mine" keeps one's own tasks and the milestones and campaigns of one's projects. Leave belongs to people; the
calendar screen combines both.
"""

import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from contexts.iam.policy import Actor, scope_filter
from kernel import clock

from ..infrastructure.models import Campaign, Milestone, Project, Task
from ..policies import PROJECTS_READ, TASKS_READ, my_projects
from .projects import invalid

MAX_DAYS = 100  # a month view with its leading and trailing weeks, or a quarter
MONTH_VIEW_DAYS = 41  # six weeks
LIMIT = 500  # per kind


@dataclass(frozen=True)
class CalendarItem:
    kind: str  # task | milestone | campaign
    id: uuid.UUID
    title: str
    start: date
    end: date
    project_id: uuid.UUID | None
    project_name: str
    status: str  # the task or campaign status; "done" or "open" for a milestone
    mine: bool  # a task assigned to the reader


def calendar(actor: Actor, *, start: date | None = None, end: date | None = None,
             mine: bool = False) -> list[CalendarItem]:  # fmt: skip
    start = start or clock.now().date().replace(day=1)
    end = end or start + timedelta(days=MONTH_VIEW_DAYS)
    if end < start:
        raise invalid(("to", "ends_before_start"))
    if (end - start).days > MAX_DAYS:
        raise invalid(("to", "range_too_long"))

    tasks = Task.objects.filter(scope_filter(actor, TASKS_READ, Task), due_date__gte=start, due_date__lte=end)
    projects = Project.objects.filter(scope_filter(actor, PROJECTS_READ, Project))
    campaigns = Campaign.objects.filter(scope_filter(actor, PROJECTS_READ, Campaign),
                                        start_date__lte=end, end_date__gte=start)  # fmt: skip
    if mine:
        tasks = tasks.filter(assignee_id=actor.membership_id)
        projects = projects.filter(my_projects(actor))
        campaigns = campaigns.filter(project__in=projects)
    milestones = Milestone.objects.filter(project__in=projects, due_date__gte=start, due_date__lte=end)

    items = [
        CalendarItem("task", t.id, t.title, t.start_date or t.due_date, t.due_date, t.project_id,
                     t.project.name if t.project else "", t.status, t.assignee_id == actor.membership_id)
        for t in tasks.select_related("project").order_by("due_date", "position")[:LIMIT]
        if t.due_date is not None
    ]  # fmt: skip
    items += [
        CalendarItem("milestone", m.id, m.title, m.due_date, m.due_date, m.project_id, m.project.name,
                     "done" if m.done else "open", False)
        for m in milestones.select_related("project").order_by("due_date")[:LIMIT]
    ]  # fmt: skip
    items += [
        CalendarItem("campaign", c.id, c.name, c.start_date, c.end_date, c.project_id,
                     c.project.name if c.project else "", c.status, False)
        for c in campaigns.select_related("project").order_by("start_date")[:LIMIT]
    ]  # fmt: skip
    return items
