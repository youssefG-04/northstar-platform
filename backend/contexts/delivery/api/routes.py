"""Delivery API (S1.5a): templates, projects (members, budget, milestones, risks, closing), tasks (board, status,
dependencies), deliverable types, deliverables (versions, review through the approvals inbox) and campaigns.
Thin: the application layer holds the rules (L-11, L-12, D-1 to D-7, D-9, D-10)."""

import re
import uuid
from dataclasses import asdict
from datetime import date, datetime
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Field, Router, Schema
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import policy

from ..application import calendar, campaigns, client_reviews, deliverables, projects, tasks
from ..policies import CLIENT_APPROVALS, PROJECTS_MANAGE, PROJECTS_READ, TASKS_ASSIGN, TASKS_READ, TASKS_WORK

router = Router(tags=["delivery"])
IfMatch = HeaderEx[str | None, P(alias="If-Match")]
SETTINGS = "org.settings:manage"


def _lock(if_match: str | None) -> int | None:
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


def _out[T: Schema](model: type[T], value: Any, response: HttpResponse | None = None, version: str = "") -> T:
    if response is not None and version:
        response["ETag"] = f'"{getattr(value, version)}"'
    return model.model_validate(asdict(value))


# schemas -----------------------------------------------------------------------------------------------------


class TemplateTaskSchema(Schema):
    title_en: str = Field("", max_length=300)
    title_ar: str = Field("", max_length=300)
    offset_days: int = Field(0, ge=0, le=3650)
    duration_days: int = Field(1, ge=1, le=3650)
    estimate_minutes: int = Field(0, ge=0, le=1_000_000)
    job_role_id: uuid.UUID | None = None


class TemplatePhaseSchema(Schema):
    name_en: str = Field("", max_length=200)
    name_ar: str = Field("", max_length=200)
    tasks: list[TemplateTaskSchema] = Field(default_factory=list, max_length=300)


class TemplateMilestoneSchema(Schema):
    title_en: str = Field("", max_length=200)
    title_ar: str = Field("", max_length=200)
    offset_days: int = Field(0, ge=0, le=3650)


class ProjectTemplateOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    service_id: uuid.UUID | None
    phases: list[TemplatePhaseSchema]
    milestones: list[TemplateMilestoneSchema]
    task_count: int
    archived: bool


class ProjectTemplateIn(Schema):
    name_en: str = Field("", max_length=200)
    name_ar: str = Field("", max_length=200)
    service_id: uuid.UUID | None = None
    phases: list[TemplatePhaseSchema] = Field(default_factory=list, max_length=30)
    milestones: list[TemplateMilestoneSchema] = Field(default_factory=list, max_length=50)
    archived: bool | None = None


class ProjectRowOut(Schema):
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID | None
    company_name_en: str
    company_name_ar: str
    manager_name: str
    status: str
    start_date: date
    due_date: date
    open_tasks: int
    done_tasks: int


class ProjectMemberOut(Schema):
    membership_id: uuid.UUID
    name: str
    responsibility: str


class MilestoneOut(Schema):
    id: uuid.UUID
    title: str
    due_date: date
    done: bool


class RiskOut(Schema):
    id: uuid.UUID
    title: str
    severity: str
    mitigation: str
    owner_id: uuid.UUID
    owner_name: str
    closed: bool


class BudgetLineOut(Schema):
    job_role_id: uuid.UUID
    minutes: int
    planned_minutes: int
    cost_minor: int | None


class PhaseOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str


class ProjectOut(Schema):
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID | None
    company_name_en: str
    company_name_ar: str
    agreement_id: uuid.UUID | None
    billable: bool
    manager_id: uuid.UUID
    manager_name: str
    start_date: date
    due_date: date
    status: str
    description: str
    version: int
    open_tasks: int
    done_tasks: int
    members: list[ProjectMemberOut]
    milestones: list[MilestoneOut]
    risks: list[RiskOut]
    budget: list[BudgetLineOut]
    phases: list[PhaseOut]
    can_manage: bool


class ProjectIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    company_id: uuid.UUID | None = None
    agreement_id: uuid.UUID | None = None
    billable: bool | None = None
    manager_id: uuid.UUID | None = None
    template_id: uuid.UUID | None = None
    start_date: date
    due_date: date | None = None
    description: str = Field("", max_length=5000)


class ProjectPatch(Schema):
    name: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=5000)
    start_date: date | None = None
    due_date: date | None = None
    status: Literal["planning", "active", "on_hold"] | None = None
    manager_id: uuid.UUID | None = None


class MemberIn(Schema):
    membership_id: uuid.UUID
    responsibility: str = Field("", max_length=200)


class BudgetIn(Schema):
    job_role_id: uuid.UUID
    minutes: int = Field(ge=0, le=10_000_000)


class BudgetLinesIn(Schema):
    lines: list[BudgetIn] = Field(max_length=100)


class MilestoneIn(Schema):
    title: str | None = Field(None, max_length=200)
    due_date: date | None = None
    done: bool | None = None


class RiskIn(Schema):
    title: str | None = Field(None, max_length=200)
    severity: Literal["low", "medium", "high"] | None = None
    mitigation: str | None = Field(None, max_length=5000)
    owner_id: uuid.UUID | None = None
    closed: bool | None = None


class TaskOut(Schema):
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


class TaskIn(Schema):
    project_id: uuid.UUID | None = None
    phase_id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str = Field("", max_length=10_000)
    assignee_id: uuid.UUID | None = None
    job_role_id: uuid.UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    estimate_minutes: int = Field(0, ge=0, le=1_000_000)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    required_skill_ids: list[uuid.UUID] = Field(default_factory=list, max_length=20)


class TaskPatch(Schema):
    title: str | None = Field(None, max_length=300)
    description: str | None = Field(None, max_length=10_000)
    assignee_id: uuid.UUID | None = None
    job_role_id: uuid.UUID | None = None
    start_date: date | None = None
    due_date: date | None = None
    estimate_minutes: int | None = Field(None, ge=0, le=1_000_000)
    priority: Literal["low", "medium", "high", "urgent"] | None = None
    required_skill_ids: list[uuid.UUID] | None = Field(None, max_length=20)


class TaskStatusIn(Schema):
    status: Literal["backlog", "to_do", "in_progress", "in_review", "cancelled"]


class DependencyIn(Schema):
    depends_on: uuid.UUID


class TaskColumnOut(Schema):
    status: str
    tasks: list[TaskOut]


class FieldSpecSchema(Schema):
    key: str = Field(max_length=40)
    label_en: str = Field("", max_length=120)
    label_ar: str = Field("", max_length=120)
    kind: Literal["text", "long_text", "date", "number", "url", "choice"]
    required: bool = False
    choices: list[str] = Field(default_factory=list, max_length=50)


class DeliverableTypeOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    unit_id: uuid.UUID | None
    fields: list[FieldSpecSchema]
    archived: bool


class DeliverableTypeIn(Schema):
    name_en: str = Field("", max_length=120)
    name_ar: str = Field("", max_length=120)
    unit_id: uuid.UUID | None = None
    fields: list[FieldSpecSchema] = Field(default_factory=list, max_length=30)
    archived: bool | None = None


class DeliverableVersionOut(Schema):
    number: int
    file_id: uuid.UUID | None
    link: str
    note: str
    submitted_by: str
    submitted_at: datetime | None
    decision: str
    reviewer: str
    review_comment: str
    decided_at: datetime | None


class DeliverableOut(Schema):
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    task_id: uuid.UUID | None
    deliverable_type_id: uuid.UUID
    type_name_en: str
    type_name_ar: str
    fields: list[FieldSpecSchema]
    title: str
    contributor_id: uuid.UUID
    contributor_name: str
    values: dict[str, Any]
    status: str
    current_version: int
    lock: int
    versions: list[DeliverableVersionOut]
    can_edit: bool
    can_review: bool


class ClientReviewOut(Schema):
    id: uuid.UUID
    number: int
    message: str
    due_on: date | None
    status: Literal["open", "approved", "changes_requested", "withdrawn"]
    requested_by_name: str
    requested_at: datetime
    decided_by_name: str
    decided_at: datetime | None


class DeliverableCommentOut(Schema):
    id: uuid.UUID
    number: int
    author_name: str
    from_client: bool
    body: str
    client_visible: bool
    created_at: datetime


class ClientSideOut(Schema):
    reviews: list[ClientReviewOut]
    comments: list[DeliverableCommentOut]
    can_request: bool
    can_withdraw: bool


class ClientReviewIn(Schema):
    number: int = Field(ge=1)  # the version to send
    message: str = Field("", max_length=5000)
    due_on: date | None = None


class DeliverableCommentIn(Schema):
    body: str = Field(max_length=5000)
    client_visible: bool = False  # N-19: internal unless the author says otherwise


class DeliverableIn(Schema):
    deliverable_type_id: uuid.UUID
    title: str = Field(min_length=1, max_length=300)
    task_id: uuid.UUID | None = None
    contributor_id: uuid.UUID | None = None
    values: dict[str, Any] = Field(default_factory=dict)


class DeliverablePatch(Schema):
    title: str | None = Field(None, max_length=300)
    values: dict[str, Any] | None = None


class SubmitVersionIn(Schema):
    file_id: uuid.UUID | None = None
    link: str = Field("", max_length=1000)
    note: str = Field("", max_length=5000)


class CampaignOut(Schema):
    id: uuid.UUID
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    project_id: uuid.UUID | None
    name: str
    channels: list[str]
    objective: str
    start_date: date
    end_date: date
    status: str
    extension_reason: str
    media_budget_minor: int
    currency: str
    version: int
    overdue: bool


class CampaignIn(Schema):
    company_id: uuid.UUID
    project_id: uuid.UUID | None = None
    name: str = Field(min_length=1, max_length=200)
    channels: list[str] = Field(default_factory=list, max_length=20)
    objective: str = Field("", max_length=300)
    start_date: date
    end_date: date
    status: Literal["planned", "active", "paused", "ended"] = "planned"
    media_budget_minor: int = Field(0, ge=0)
    currency: str = Field("EGP", min_length=3, max_length=3)
    extension_reason: str = Field("", max_length=2000)


class CampaignPatch(Schema):
    name: str | None = Field(None, max_length=200)
    channels: list[str] | None = Field(None, max_length=20)
    objective: str | None = Field(None, max_length=300)
    start_date: date | None = None
    end_date: date | None = None
    status: Literal["planned", "active", "paused", "ended"] | None = None
    media_budget_minor: int | None = Field(None, ge=0)
    extension_reason: str | None = Field(None, max_length=2000)


def _iso(data: dict[str, Any]) -> dict[str, Any]:
    return {
        k: (v.isoformat() if isinstance(v, date) else str(v) if isinstance(v, uuid.UUID) else v)
        for k, v in data.items()
    }


# templates ---------------------------------------------------------------------------------------------------


@router.get("/project-templates", response=list[ProjectTemplateOut])
@policy.permission(PROJECTS_READ, PROJECTS_MANAGE)
def list_templates(request: HttpRequest) -> list[ProjectTemplateOut]:
    return [_out(ProjectTemplateOut, t) for t in projects.list_templates()]


@router.post("/project-templates", response={201: ProjectTemplateOut})
@policy.permission(PROJECTS_MANAGE, SETTINGS)
def create_template(request: HttpRequest, payload: ProjectTemplateIn) -> Status[ProjectTemplateOut]:
    view = projects.save_template(policy.current_actor(request), None, payload.model_dump(mode="json"))
    return Status(201, _out(ProjectTemplateOut, view))


@router.put("/project-templates/{template_id}", response=ProjectTemplateOut)
@policy.permission(PROJECTS_MANAGE, SETTINGS)
def update_template(request: HttpRequest, template_id: uuid.UUID, payload: ProjectTemplateIn) -> ProjectTemplateOut:
    return _out(ProjectTemplateOut, projects.save_template(policy.current_actor(request), template_id,
                                                           payload.model_dump(mode="json")))  # fmt: skip


# projects ----------------------------------------------------------------------------------------------------


@router.get("/projects", response=list[ProjectRowOut])
@policy.permission(PROJECTS_READ, PROJECTS_MANAGE)
def list_projects(
    request: HttpRequest, status: QueryEx[str, P(alias="filter[status]")] = "", q: str = ""
) -> list[ProjectRowOut]:
    return [_out(ProjectRowOut, r) for r in projects.list_projects(policy.current_actor(request), status=status, q=q)]


@router.post("/projects", response={201: ProjectOut})
@policy.permission(PROJECTS_MANAGE)
def create_project(request: HttpRequest, response: HttpResponse, payload: ProjectIn) -> Status[ProjectOut]:
    view = projects.create_project(policy.current_actor(request), _iso(payload.model_dump(exclude_unset=True)))
    response["Location"] = f"/api/v1/projects/{view.id}"
    return Status(201, _out(ProjectOut, view, response, "version"))


@router.get("/projects/{project_id}", response=ProjectOut)
@policy.permission(PROJECTS_READ, PROJECTS_MANAGE)
def get_project(request: HttpRequest, response: HttpResponse, project_id: uuid.UUID) -> ProjectOut:
    return _out(ProjectOut, projects.get_project(policy.current_actor(request), project_id), response, "version")


@router.patch("/projects/{project_id}", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def update_project(
    request: HttpRequest, response: HttpResponse, project_id: uuid.UUID, payload: ProjectPatch,
    if_match: IfMatch = None,
) -> ProjectOut:  # fmt: skip
    """D-9: administered by the project's manager (refused for other readers)."""
    view = projects.update_project(policy.current_actor(request), project_id,
                                   _iso(payload.model_dump(exclude_unset=True)), lock=_lock(if_match))  # fmt: skip
    return _out(ProjectOut, view, response, "version")


@router.post("/projects/{project_id}/close", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def close_project(
    request: HttpRequest, response: HttpResponse, project_id: uuid.UUID, if_match: IfMatch = None
) -> ProjectOut:
    """L-12: refused while tasks are open, deliverables unapproved or milestones open (the counts are named)."""
    view = projects.close_project(policy.current_actor(request), project_id, lock=_lock(if_match))
    return _out(ProjectOut, view, response, "version")


@router.post("/projects/{project_id}/members", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def add_member(request: HttpRequest, project_id: uuid.UUID, payload: MemberIn) -> ProjectOut:
    view = projects.add_member(policy.current_actor(request), project_id, payload.membership_id, payload.responsibility)
    return _out(ProjectOut, view)


@router.delete("/projects/{project_id}/members/{membership_id}", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def remove_member(request: HttpRequest, project_id: uuid.UUID, membership_id: uuid.UUID) -> ProjectOut:
    return _out(ProjectOut, projects.remove_member(policy.current_actor(request), project_id, membership_id))


@router.put("/projects/{project_id}/budget", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def set_budget(request: HttpRequest, project_id: uuid.UUID, payload: BudgetLinesIn) -> ProjectOut:
    lines = [{"job_role_id": str(b.job_role_id), "minutes": b.minutes} for b in payload.lines]
    return _out(ProjectOut, projects.set_budget(policy.current_actor(request), project_id, lines))


@router.post("/projects/{project_id}/milestones", response={201: ProjectOut})
@policy.permission(PROJECTS_MANAGE)
def add_milestone(request: HttpRequest, project_id: uuid.UUID, payload: MilestoneIn) -> Status[ProjectOut]:
    view = projects.save_milestone(policy.current_actor(request), project_id, None,
                                   _iso(payload.model_dump(exclude_unset=True)))  # fmt: skip
    return Status(201, _out(ProjectOut, view))


@router.patch("/projects/{project_id}/milestones/{milestone_id}", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def update_milestone(
    request: HttpRequest, project_id: uuid.UUID, milestone_id: uuid.UUID, payload: MilestoneIn
) -> ProjectOut:
    view = projects.save_milestone(policy.current_actor(request), project_id, milestone_id,
                                   _iso(payload.model_dump(exclude_unset=True)))  # fmt: skip
    return _out(ProjectOut, view)


@router.post("/projects/{project_id}/risks", response={201: ProjectOut})
@policy.permission(PROJECTS_MANAGE)
def add_risk(request: HttpRequest, project_id: uuid.UUID, payload: RiskIn) -> Status[ProjectOut]:
    view = projects.save_risk(policy.current_actor(request), project_id, None,
                              _iso(payload.model_dump(exclude_unset=True)))  # fmt: skip
    return Status(201, _out(ProjectOut, view))


@router.patch("/projects/{project_id}/risks/{risk_id}", response=ProjectOut)
@policy.permission(PROJECTS_MANAGE)
def update_risk(request: HttpRequest, project_id: uuid.UUID, risk_id: uuid.UUID, payload: RiskIn) -> ProjectOut:
    view = projects.save_risk(policy.current_actor(request), project_id, risk_id,
                              _iso(payload.model_dump(exclude_unset=True)))  # fmt: skip
    return _out(ProjectOut, view)


class StaffOut(Schema):
    membership_id: uuid.UUID
    name: str
    manages_projects: bool


@router.get("/delivery/people", response=list[StaffOut])
@policy.permission(PROJECTS_MANAGE, TASKS_ASSIGN)
def staffing(request: HttpRequest) -> list[StaffOut]:
    """People one may put on projects or tasks (the choices; D-1 and D-9 decide)."""
    return [_out(StaffOut, s) for s in tasks.staffing(policy.current_actor(request))]


# tasks -------------------------------------------------------------------------------------------------------

TASK_READERS = (TASKS_READ, TASKS_WORK, TASKS_ASSIGN)


@router.get("/tasks", response=list[TaskOut])
@policy.permission(*TASK_READERS)
def list_tasks(
    request: HttpRequest, project_id: QueryEx[uuid.UUID | None, P(alias="filter[project_id]")] = None,
    mine: QueryEx[bool, P(alias="filter[mine]")] = False, status: QueryEx[str, P(alias="filter[status]")] = "",
    q: str = "",
) -> list[TaskOut]:  # fmt: skip
    rows = tasks.list_tasks(policy.current_actor(request), project_id=project_id, mine=mine, status=status, q=q)
    return [_out(TaskOut, t) for t in rows]


@router.get("/tasks/board", response=list[TaskColumnOut])
@policy.permission(*TASK_READERS)
def task_board(
    request: HttpRequest, project_id: QueryEx[uuid.UUID | None, P(alias="filter[project_id]")] = None,
    mine: QueryEx[bool, P(alias="filter[mine]")] = False,
) -> list[TaskColumnOut]:  # fmt: skip
    columns = tasks.board(policy.current_actor(request), project_id=project_id, mine=mine)
    return [TaskColumnOut(status=c.status, tasks=[_out(TaskOut, t) for t in c.tasks]) for c in columns]


@router.post("/tasks", response={201: TaskOut})
@policy.permission(TASKS_ASSIGN)
def create_task(request: HttpRequest, response: HttpResponse, payload: TaskIn) -> Status[TaskOut]:
    view = tasks.create_task(policy.current_actor(request), _iso(payload.model_dump()))
    return Status(201, _out(TaskOut, view, response, "version"))


@router.get("/tasks/{task_id}", response=TaskOut)
@policy.permission(*TASK_READERS)
def get_task(request: HttpRequest, response: HttpResponse, task_id: uuid.UUID) -> TaskOut:
    return _out(TaskOut, tasks.get_task(policy.current_actor(request), task_id), response, "version")


@router.patch("/tasks/{task_id}", response=TaskOut)
@policy.permission(TASKS_WORK, TASKS_ASSIGN)
def update_task(
    request: HttpRequest, response: HttpResponse, task_id: uuid.UUID, payload: TaskPatch, if_match: IfMatch = None
) -> TaskOut:
    """D-3: planning fields by a responsible supervisor only; D-2 keeps tasks with deliverables in place."""
    data = payload.model_dump(exclude_unset=True)
    if "required_skill_ids" in data and data["required_skill_ids"] is not None:
        data["required_skill_ids"] = [str(s) for s in data["required_skill_ids"]]
    view = tasks.update_task(policy.current_actor(request), task_id, _iso(data), lock=_lock(if_match))
    return _out(TaskOut, view, response, "version")


@router.post("/tasks/{task_id}/status", response=TaskOut)
@policy.permission(TASKS_WORK, TASKS_ASSIGN)
def set_task_status(
    request: HttpRequest, response: HttpResponse, task_id: uuid.UUID, payload: TaskStatusIn, if_match: IfMatch = None
) -> TaskOut:
    """In review opens the quality approval (D-5); done is reached only through it."""
    view = tasks.set_status(policy.current_actor(request), task_id, payload.status, lock=_lock(if_match))
    return _out(TaskOut, view, response, "version")


@router.post("/tasks/{task_id}/dependencies", response=TaskOut)
@policy.permission(TASKS_ASSIGN)
def add_dependency(request: HttpRequest, task_id: uuid.UUID, payload: DependencyIn) -> TaskOut:
    return _out(TaskOut, tasks.add_dependency(policy.current_actor(request), task_id, payload.depends_on))


@router.delete("/tasks/{task_id}/dependencies/{depends_on}", response=TaskOut)
@policy.permission(TASKS_ASSIGN)
def remove_dependency(request: HttpRequest, task_id: uuid.UUID, depends_on: uuid.UUID) -> TaskOut:
    return _out(TaskOut, tasks.remove_dependency(policy.current_actor(request), task_id, depends_on))


# deliverables ------------------------------------------------------------------------------------------------


@router.get("/deliverable-types", response=list[DeliverableTypeOut])
@policy.member()
def list_deliverable_types(request: HttpRequest) -> list[DeliverableTypeOut]:
    return [_out(DeliverableTypeOut, t) for t in deliverables.list_types()]


@router.post("/deliverable-types", response={201: DeliverableTypeOut})
@policy.permission(PROJECTS_MANAGE, SETTINGS)
def create_deliverable_type(request: HttpRequest, payload: DeliverableTypeIn) -> Status[DeliverableTypeOut]:
    view = deliverables.save_type(policy.current_actor(request), None, payload.model_dump(mode="json"))
    return Status(201, _out(DeliverableTypeOut, view))


@router.put("/deliverable-types/{type_id}", response=DeliverableTypeOut)
@policy.permission(PROJECTS_MANAGE, SETTINGS)
def update_deliverable_type(request: HttpRequest, type_id: uuid.UUID, payload: DeliverableTypeIn) -> DeliverableTypeOut:
    return _out(DeliverableTypeOut, deliverables.save_type(policy.current_actor(request), type_id,
                                                           payload.model_dump(mode="json")))  # fmt: skip


@router.get("/deliverables", response=list[DeliverableOut])
@policy.permission(PROJECTS_READ, TASKS_READ)
def list_deliverables(
    request: HttpRequest, project_id: QueryEx[uuid.UUID | None, P(alias="filter[project_id]")] = None,
    status: QueryEx[str, P(alias="filter[status]")] = "",
) -> list[DeliverableOut]:  # fmt: skip
    rows = deliverables.list_deliverables(policy.current_actor(request), project_id=project_id, status=status)
    return [_out(DeliverableOut, d) for d in rows]


@router.post("/projects/{project_id}/deliverables", response={201: DeliverableOut})
@policy.permission(TASKS_WORK, PROJECTS_MANAGE)
def create_deliverable(
    request: HttpRequest, response: HttpResponse, project_id: uuid.UUID, payload: DeliverableIn
) -> Status[DeliverableOut]:
    view = deliverables.create_deliverable(policy.current_actor(request), project_id, _iso(payload.model_dump()))
    return Status(201, _out(DeliverableOut, view, response, "lock"))


@router.get("/deliverables/{deliverable_id}", response=DeliverableOut)
@policy.permission(PROJECTS_READ, TASKS_READ)
def get_deliverable(request: HttpRequest, response: HttpResponse, deliverable_id: uuid.UUID) -> DeliverableOut:
    view = deliverables.get_deliverable(policy.current_actor(request), deliverable_id)
    return _out(DeliverableOut, view, response, "lock")


@router.patch("/deliverables/{deliverable_id}", response=DeliverableOut)
@policy.permission(TASKS_WORK, PROJECTS_MANAGE)
def update_deliverable(
    request: HttpRequest, response: HttpResponse, deliverable_id: uuid.UUID, payload: DeliverablePatch,
    if_match: IfMatch = None,
) -> DeliverableOut:  # fmt: skip
    view = deliverables.update_deliverable(policy.current_actor(request), deliverable_id,
                                           payload.model_dump(exclude_unset=True), lock=_lock(if_match))  # fmt: skip
    return _out(DeliverableOut, view, response, "lock")


@router.post("/deliverables/{deliverable_id}/submit", response=DeliverableOut)
@policy.permission(TASKS_WORK, PROJECTS_MANAGE)
def submit_deliverable(
    request: HttpRequest, response: HttpResponse, deliverable_id: uuid.UUID, payload: SubmitVersionIn,
    if_match: IfMatch = None,
) -> DeliverableOut:  # fmt: skip
    """D-7 required fields, then internal review of this exact version in the approvals inbox (D-6)."""
    view = deliverables.submit_version(policy.current_actor(request), deliverable_id, _iso(payload.model_dump()),
                                       lock=_lock(if_match))  # fmt: skip
    return _out(DeliverableOut, view, response, "lock")


@router.get("/deliverables/{deliverable_id}/client", response=ClientSideOut)
@policy.permission(PROJECTS_READ, TASKS_READ)
def deliverable_client_side(request: HttpRequest, deliverable_id: uuid.UUID) -> ClientSideOut:
    """The client's decisions on this deliverable, and the comments on it."""
    return _out(ClientSideOut, client_reviews.client_side(policy.current_actor(request), deliverable_id))


@router.post("/deliverables/{deliverable_id}/client-reviews", response={201: ClientSideOut})
@policy.permission(CLIENT_APPROVALS, feature="portal")
def request_client_review(
    request: HttpRequest, deliverable_id: uuid.UUID, payload: ClientReviewIn
) -> Status[ClientSideOut]:
    """Send a version approved internally to the client's portal (N-4: the decision stays with that version)."""
    view = client_reviews.request_review(policy.current_actor(request), deliverable_id, payload.model_dump())
    return Status(201, _out(ClientSideOut, view))


@router.post("/deliverables/{deliverable_id}/client-reviews/withdraw", response=ClientSideOut)
@policy.permission(CLIENT_APPROVALS)
def withdraw_client_review(request: HttpRequest, deliverable_id: uuid.UUID) -> ClientSideOut:
    return _out(ClientSideOut, client_reviews.withdraw(policy.current_actor(request), deliverable_id))


@router.post("/deliverables/{deliverable_id}/comments", response={201: ClientSideOut})
@policy.permission(TASKS_WORK, PROJECTS_MANAGE, CLIENT_APPROVALS)
def comment_on_deliverable(
    request: HttpRequest, deliverable_id: uuid.UUID, payload: DeliverableCommentIn
) -> Status[ClientSideOut]:
    view = client_reviews.comment(policy.current_actor(request), deliverable_id, payload.body,
                                  client_visible=payload.client_visible)  # fmt: skip
    return Status(201, _out(ClientSideOut, view))


# campaigns ---------------------------------------------------------------------------------------------------


@router.get("/campaigns", response=list[CampaignOut])
@policy.permission(PROJECTS_READ, PROJECTS_MANAGE)
def list_campaigns(
    request: HttpRequest, company_id: QueryEx[uuid.UUID | None, P(alias="filter[company_id]")] = None
) -> list[CampaignOut]:
    return [
        _out(CampaignOut, c) for c in campaigns.list_campaigns(policy.current_actor(request), company_id=company_id)
    ]


@router.post("/campaigns", response={201: CampaignOut})
@policy.permission(PROJECTS_MANAGE)
def create_campaign(request: HttpRequest, response: HttpResponse, payload: CampaignIn) -> Status[CampaignOut]:
    view = campaigns.create_campaign(policy.current_actor(request), _iso(payload.model_dump()))
    return Status(201, _out(CampaignOut, view, response, "version"))


@router.patch("/campaigns/{campaign_id}", response=CampaignOut)
@policy.permission(PROJECTS_MANAGE)
def update_campaign(
    request: HttpRequest, response: HttpResponse, campaign_id: uuid.UUID, payload: CampaignPatch,
    if_match: IfMatch = None,
) -> CampaignOut:  # fmt: skip
    """D-10: an active campaign past its end date needs an extension reason."""
    view = campaigns.update_campaign(policy.current_actor(request), campaign_id,
                                     _iso(payload.model_dump(exclude_unset=True)), lock=_lock(if_match))  # fmt: skip
    return _out(CampaignOut, view, response, "version")


# calendar ----------------------------------------------------------------------------------------------------


class CalendarItemOut(Schema):
    kind: Literal["task", "milestone", "campaign"]
    id: uuid.UUID
    title: str
    start: date
    end: date
    project_id: uuid.UUID | None
    project_name: str
    status: str
    mine: bool


@router.get("/delivery/calendar", response=list[CalendarItemOut])
@policy.permission(*TASK_READERS, PROJECTS_READ, PROJECTS_MANAGE)
def delivery_calendar(
    request: HttpRequest, start: QueryEx[date | None, P(alias="from")] = None,
    end: QueryEx[date | None, P(alias="to")] = None,
    mine: QueryEx[bool, P(alias="filter[mine]")] = False,
) -> list[CalendarItemOut]:  # fmt: skip
    """Task deadlines, milestones and campaign periods between two dates (at most 100 days; by default the current
    month as a month view shows it), each within reach."""
    rows = calendar.calendar(policy.current_actor(request), start=start, end=end, mine=mine)
    return [_out(CalendarItemOut, r) for r in rows]
