"""Projects (FR-DEL-01, FR-DEL-05; L-11, L-12, D-9).

- Created from a template (phases, tasks at relative days with estimates and job roles, milestones) or blank.
- L-11: a billable project names an approved or active agreement of the same client; internal projects have none.
- D-9: members, milestones and risks are administered by the project's manager (or organization-wide project
  managers); a risk's owner is a member.
- L-12: closing is refused while tasks are open, deliverables unapproved or milestones open, naming the counts.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.utils import translation

from contexts.commercial.application import catalogue
from contexts.iam import directory
from contexts.iam.policy import Actor, can, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.rules import OPEN_TASK, SEVERITIES, Blockers
from ..infrastructure.models import (
    BudgetLine,
    Deliverable,
    Milestone,
    Phase,
    Project,
    ProjectMember,
    ProjectTemplate,
    Risk,
    Task,
)
from ..policies import PROJECTS_MANAGE, PROJECTS_READ

MAX_TEMPLATE_TASKS = 300


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def _date(data: Mapping[str, Any], name: str, *, required: bool = True) -> date | None:
    value = data.get(name)
    if value in (None, ""):
        if required:
            raise invalid((name, "required"))
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise invalid((name, "invalid_date")) from None


# templates -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TemplateView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    service_id: uuid.UUID | None
    phases: list[dict[str, Any]]
    milestones: list[dict[str, Any]]
    task_count: int
    archived: bool


def _template_view(t: ProjectTemplate) -> TemplateView:
    count = sum(len(p.get("tasks") or []) for p in t.phases)
    return TemplateView(
        t.id, t.name_en, t.name_ar, t.service_id, t.phases, t.milestones, count, t.archived_at is not None
    )


def list_templates() -> list[TemplateView]:
    return [_template_view(t) for t in ProjectTemplate.objects.order_by("name_en", "name_ar")]


def _check_phases(raw: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    phases, total = [], 0
    for i, phase in enumerate(raw):
        names = (str(phase.get("name_en") or "").strip()[:200], str(phase.get("name_ar") or "").strip()[:200])
        if not any(names):
            raise invalid((f"phases[{i}].name_en", "name_required"))
        tasks = []
        for j, task in enumerate(phase.get("tasks") or []):
            title = (str(task.get("title_en") or "").strip()[:300], str(task.get("title_ar") or "").strip()[:300])
            if not any(title):
                raise invalid((f"phases[{i}].tasks[{j}].title_en", "name_required"))
            try:
                offset, duration = int(task.get("offset_days") or 0), int(task.get("duration_days") or 1)
                minutes = int(task.get("estimate_minutes") or 0)
            except (TypeError, ValueError):
                raise invalid((f"phases[{i}].tasks[{j}]", "invalid")) from None
            if not (0 <= offset <= 3650 and 1 <= duration <= 3650 and 0 <= minutes <= 1_000_000):
                raise invalid((f"phases[{i}].tasks[{j}]", "invalid"))
            tasks.append({"title_en": title[0], "title_ar": title[1], "offset_days": offset,
                          "duration_days": duration, "estimate_minutes": minutes,
                          "job_role_id": str(task["job_role_id"]) if task.get("job_role_id") else None})  # fmt: skip
        total += len(tasks)
        phases.append({"name_en": names[0], "name_ar": names[1], "tasks": tasks})
    if total > MAX_TEMPLATE_TASKS:
        raise invalid(("phases", "too_many_tasks"))
    return phases


def save_template(actor: Actor, template_id: uuid.UUID | None, data: Mapping[str, Any]) -> TemplateView:
    names = (str(data.get("name_en") or "").strip()[:200], str(data.get("name_ar") or "").strip()[:200])
    if not any(names):
        raise invalid(("name_en", "name_required"))
    row = ProjectTemplate() if template_id is None else ProjectTemplate.objects.filter(id=template_id).first()
    if row is None:
        raise Problem("not_found")
    row.name_en, row.name_ar = names
    row.service_id = uuid.UUID(str(data["service_id"])) if data.get("service_id") else None
    row.phases = _check_phases(data.get("phases") or [])
    milestones = []
    for k, m in enumerate(data.get("milestones") or []):
        title = (str(m.get("title_en") or "").strip()[:200], str(m.get("title_ar") or "").strip()[:200])
        if not any(title):
            raise invalid((f"milestones[{k}].title_en", "name_required"))
        milestones.append({"title_en": title[0], "title_ar": title[1], "offset_days": int(m.get("offset_days") or 0)})
    row.milestones = milestones
    if data.get("archived") is not None:
        row.archived_at = (row.archived_at or clock.now()) if data["archived"] else None
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        raise invalid(("service_id", "invalid_choice")) from None
    audit.record("delivery.template.saved", "project_template", row.id, {"name_en": row.name_en},
                 actor_id=actor.identity_id)  # fmt: skip
    return _template_view(row)


# projects ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class MemberView:
    membership_id: uuid.UUID
    name: str
    responsibility: str


@dataclass(frozen=True)
class MilestoneView:
    id: uuid.UUID
    title: str
    due_date: date
    done: bool


@dataclass(frozen=True)
class RiskView:
    id: uuid.UUID
    title: str
    severity: str
    mitigation: str
    owner_id: uuid.UUID
    owner_name: str
    closed: bool


@dataclass(frozen=True)
class BudgetView:
    job_role_id: uuid.UUID
    minutes: int
    planned_minutes: int  # estimates of the project's tasks with this role
    cost_minor: int | None  # COST holders only (standard role rates, never pay)


@dataclass(frozen=True)
class ProjectView:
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
    members: list[MemberView]
    milestones: list[MilestoneView]
    risks: list[RiskView]
    budget: list[BudgetView]
    phases: list[dict[str, Any]]
    can_manage: bool


@dataclass(frozen=True)
class ProjectRow:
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


def _readable(actor: Actor) -> Any:
    return Project.objects.filter(scope_filter(actor, PROJECTS_READ, Project)).select_related("company")


def list_projects(actor: Actor, *, status: str = "", q: str = "") -> list[ProjectRow]:
    rows = (
        _readable(actor)
        .select_related("company")
        .annotate(
            open_count=Count("tasks", filter=Q(tasks__status__in=OPEN_TASK)),
            done_count=Count("tasks", filter=Q(tasks__status="done")),
        )
    )
    if status:
        rows = rows.filter(status=status)
    if q.strip():
        rows = rows.filter(Q(name__icontains=q.strip()) | Q(number__icontains=q.strip()))
    rows = list(rows.order_by("-created_at")[:300])
    people = directory.members([r.manager_id for r in rows])
    return [
        ProjectRow(r.id, r.number, r.name, r.company_id, r.company.name_en if r.company else "",
                   r.company.name_ar if r.company else "",
                   people[r.manager_id].name if r.manager_id in people else "", r.status, r.start_date, r.due_date,
                   r.open_count, r.done_count)
        for r in rows
    ]  # fmt: skip


def manages(actor: Actor, project: Project) -> bool:
    """D-9: the project's manager, or someone who manages projects organization-wide or above its unit."""
    return project.manager_id == actor.membership_id or (
        can(actor, PROJECTS_MANAGE, project) and bool(set(actor.scopes(PROJECTS_MANAGE)) & {"A", "D", "T", "C"})
    )


def get_project(actor: Actor, project_id: uuid.UUID) -> ProjectView:
    p = _readable(actor).filter(id=project_id).first()
    if p is None:
        raise Problem("not_found")
    members = list(ProjectMember.objects.filter(project=p).order_by("added_at"))
    risks = list(Risk.objects.filter(project=p).order_by("closed", "-created_at"))
    people = directory.members([p.manager_id, *[m.membership_id for m in members], *[r.owner_id for r in risks]])
    counts = Task.objects.filter(project=p).aggregate(
        open=Count("id", filter=Q(status__in=OPEN_TASK)), done=Count("id", filter=Q(status="done"))
    )
    estimates: dict[uuid.UUID, int] = {}
    for role_id, minutes in (
        Task.objects.filter(project=p, job_role__isnull=False)
        .exclude(status="cancelled")
        .values_list("job_role_id", "estimate_minutes")
    ):
        estimates[role_id] = estimates.get(role_id, 0) + minutes
    costs = catalogue.hourly_costs("EGP", p.start_date) if catalogue.can_see_cost(actor) else None
    budget = [
        BudgetView(b.job_role_id, b.minutes, estimates.get(b.job_role_id, 0),
                   (costs[b.job_role_id] * b.minutes // 60) if costs and b.job_role_id in costs else None)
        for b in BudgetLine.objects.filter(project=p)
    ]  # fmt: skip

    def name(mid: uuid.UUID) -> str:
        return people[mid].name if mid in people else ""

    return ProjectView(
        p.id, p.number, p.name, p.company_id, p.company.name_en if p.company else "",
        p.company.name_ar if p.company else "", p.agreement_id, p.billable, p.manager_id, name(p.manager_id),
        p.start_date, p.due_date, p.status, p.description, p.version, counts["open"], counts["done"],
        [MemberView(m.membership_id, name(m.membership_id), m.responsibility) for m in members],
        [MilestoneView(m.id, m.title, m.due_date, m.done)
         for m in Milestone.objects.filter(project=p).order_by("due_date")],
        [RiskView(r.id, r.title, r.severity, r.mitigation, r.owner_id, name(r.owner_id), r.closed) for r in risks],
        budget,
        [{"id": str(ph.id), "name_en": ph.name_en, "name_ar": ph.name_ar}
         for ph in Phase.objects.filter(project=p).order_by("position")],
        manages(actor, p),
    )  # fmt: skip


def _next_number(today: date) -> str:
    prefix = f"PJ-{today.year}-"
    last = (
        Project.objects.filter(number__startswith=prefix).order_by("-number").values_list("number", flat=True).first()
    )
    return f"{prefix}{(int(last.rsplit('-', 1)[1]) + 1) if last else 1:04d}"


def _check_agreement(company_id: uuid.UUID | None, agreement_id: uuid.UUID | None, billable: bool) -> None:
    """L-11: a billable project needs an approved (or active) agreement of the same client."""
    if not billable:
        return
    if agreement_id is None:
        raise invalid(("agreement_id", "agreement_required"))
    from contexts.commercial.application import agreements as commercial

    status = commercial.status_of(agreement_id)
    if status is None or status[0] not in ("approved", "active"):
        raise invalid(("agreement_id", "agreement_not_approved"))
    if status[1] != company_id:
        raise invalid(("agreement_id", "agreement_of_another_client"))


def create_project(actor: Actor, data: Mapping[str, Any]) -> ProjectView:
    name = str(data.get("name") or "").strip()[:200]
    if not name:
        raise invalid(("name", "required"))
    start = _date(data, "start_date")
    assert start is not None
    template = None
    if data.get("template_id"):
        template = ProjectTemplate.objects.filter(id=data["template_id"], archived_at__isnull=True).first()
        if template is None:
            raise invalid(("template_id", "invalid_choice"))
    company_id = uuid.UUID(str(data["company_id"])) if data.get("company_id") else None
    agreement_id = uuid.UUID(str(data["agreement_id"])) if data.get("agreement_id") else None
    billable = bool(data.get("billable", agreement_id is not None))
    if company_id is not None:
        from contexts.crm.application import companies as crm

        crm.get_company(actor, company_id)  # 404 when the client is outside the actor's reach
    elif billable:
        raise invalid(("company_id", "required"))
    _check_agreement(company_id, agreement_id, billable)
    manager = uuid.UUID(str(data.get("manager_id") or actor.membership_id))
    if manager not in directory.holders_of_permission(PROJECTS_MANAGE, [manager]):
        raise invalid(("manager_id", "invalid_member"))  # D-9: the manager administers it, so must manage projects
    span = max((t["offset_days"] + t["duration_days"] for ph in (template.phases if template else [])
                for t in ph["tasks"]), default=30)  # fmt: skip
    due = _date(data, "due_date", required=False) or start + timedelta(days=span)
    if due < start:
        raise invalid(("due_date", "ends_before_start"))
    for _ in range(3):
        project = Project(
            number=_next_number(start), name=name, company_id=company_id,
            agreement_id=agreement_id if billable else None,
            billable=billable, manager_id=manager, owning_unit_id=org.home_units([manager]).get(manager),
            template=template, start_date=start, due_date=due, description=str(data.get("description") or "")[:5000],
            created_by_id=actor.membership_id,
        )  # fmt: skip
        try:
            with transaction.atomic():
                project.save(force_insert=True)
            break
        except IntegrityError:
            continue
    else:
        raise Problem("conflict.duplicate")
    ProjectMember(project=project, membership_id=manager, responsibility="Project manager").save(force_insert=True)
    if template is not None:
        _instantiate(actor, project, template)
    audit.record("delivery.project.created", "project", project.id,
                 {"number": project.number, "billable": billable, "agreement_id": str(agreement_id or ""),
                  "template_id": str(template.id) if template else ""}, actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("delivery.project_created", {"project_id": str(project.id)})
    return get_project(actor, project.id)


def _instantiate(actor: Actor, project: Project, template: ProjectTemplate) -> None:
    """Phases, backlog tasks at their dates, budget hours by job role, and milestones from the template. A task or a
    milestone has one title: the template's in the language the person creating the project works in, or its other
    language when that one is empty."""
    arabic = (translation.get_language() or "").startswith("ar")

    def title(item: Mapping[str, Any]) -> str:
        en, ar = str(item.get("title_en") or ""), str(item.get("title_ar") or "")
        return (ar or en) if arabic else (en or ar)

    budget: dict[uuid.UUID, int] = {}
    position = 0
    for i, ph in enumerate(template.phases):
        phase = Phase(project=project, position=i, name_en=ph["name_en"], name_ar=ph["name_ar"])
        phase.save(force_insert=True)
        tasks = []
        for t in ph["tasks"]:
            start = project.start_date + timedelta(days=t["offset_days"])
            role = uuid.UUID(t["job_role_id"]) if t.get("job_role_id") else None
            tasks.append(Task(project=project, phase=phase, title=title(t), start_date=start,
                              due_date=start + timedelta(days=t["duration_days"] - 1), job_role_id=role,
                              estimate_minutes=t["estimate_minutes"], position=position, status="backlog",
                              created_by_id=actor.membership_id))  # fmt: skip
            position += 1
            if role:
                budget[role] = budget.get(role, 0) + t["estimate_minutes"]
        Task.objects.bulk_create(tasks)
    BudgetLine.objects.bulk_create([BudgetLine(project=project, job_role_id=r, minutes=m) for r, m in budget.items()])
    Milestone.objects.bulk_create([
        Milestone(project=project, title=title(m),
                  due_date=project.start_date + timedelta(days=m["offset_days"]))
        for m in template.milestones
    ])  # fmt: skip


def _locked(actor: Actor, project_id: uuid.UUID, *, lock: int | None = None, check: bool = False) -> Project:
    p: Project | None = _readable(actor).select_for_update(of=("self",)).filter(id=project_id).first()
    if p is None:
        raise Problem("not_found")
    if not manages(actor, p):
        raise Problem("policy.forbidden", "Only the project's manager administers it.")  # D-9
    if check:
        if lock is None:
            raise Problem("conflict.precondition_required")
        if lock != p.version:
            raise Problem("conflict.version_mismatch", extra={"current_version": p.version})
    return p


def _touch(p: Project) -> None:
    p.version += 1
    p.save()


def update_project(actor: Actor, project_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None) -> ProjectView:
    p = _locked(actor, project_id, lock=lock, check=True)
    if p.status in ("closed", "cancelled"):
        raise Problem("state.invalid_transition", "A closed project does not change.")
    if "name" in data:
        p.name = str(data["name"] or p.name).strip()[:200]
    if "description" in data:
        p.description = str(data["description"] or "")[:5000]
    for name in ("start_date", "due_date"):
        if name in data:
            setattr(p, name, _date(data, name))
    if p.due_date < p.start_date:
        raise invalid(("due_date", "ends_before_start"))
    if "status" in data:
        if data["status"] not in ("planning", "active", "on_hold"):
            raise invalid(("status", "invalid_choice"))  # closing has its own action (L-12)
        p.status = data["status"]
    if data.get("manager_id"):
        manager = uuid.UUID(str(data["manager_id"]))
        if manager not in directory.holders_of_permission(PROJECTS_MANAGE, [manager]):
            raise invalid(("manager_id", "invalid_member"))
        p.manager_id, p.owning_unit_id = manager, org.home_units([manager]).get(manager)
        ProjectMember.objects.get_or_create(project=p, membership_id=manager)
    _touch(p)
    audit.record("delivery.project.updated", "project", p.id, {"fields": sorted(data)}, actor_id=actor.identity_id)
    return get_project(actor, p.id)


def blockers(project: Project) -> Blockers:
    return Blockers(
        Task.objects.filter(project=project, status__in=OPEN_TASK).count(),
        Deliverable.objects.filter(project=project).exclude(status="approved").count(),
        Milestone.objects.filter(project=project, done=False).count(),
    )


def close_project(actor: Actor, project_id: uuid.UUID, *, lock: int | None) -> ProjectView:
    """L-12: only when every task is finished, every deliverable approved and every milestone done."""
    p = _locked(actor, project_id, lock=lock, check=True)
    if p.status in ("closed", "cancelled"):
        raise Problem("state.invalid_transition", "This project is already closed.")
    found = blockers(p)
    if found.any:
        raise Problem("state.invalid_transition", "Finish the open work before closing the project.", extra={
            "blocking": {"open_tasks": found.open_tasks, "unapproved_deliverables": found.unapproved_deliverables,
                         "open_milestones": found.open_milestones},
        })  # fmt: skip
    p.status, p.closed_at = "closed", clock.now()
    _touch(p)
    audit.record("delivery.project.closed", "project", p.id, {}, actor_id=actor.identity_id)
    outbox.emit("delivery.project_closed", {"project_id": str(p.id)})
    return get_project(actor, p.id)


# members, budget, milestones, risks (D-9) --------------------------------------------------------------------


def add_member(actor: Actor, project_id: uuid.UUID, membership_id: uuid.UUID, responsibility: str) -> ProjectView:
    p = _locked(actor, project_id)
    if membership_id not in directory.active_staff([membership_id]):
        raise invalid(("membership_id", "invalid_member"))
    ProjectMember.objects.get_or_create(project=p, membership_id=membership_id,
                                        defaults={"responsibility": responsibility.strip()[:200]})  # fmt: skip
    audit.record("delivery.member.added", "project", p.id, {"membership_id": str(membership_id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_project(actor, p.id)


def remove_member(actor: Actor, project_id: uuid.UUID, membership_id: uuid.UUID) -> ProjectView:
    p = _locked(actor, project_id)
    if membership_id == p.manager_id:
        raise invalid(("membership_id", "manager_stays"))
    if Risk.objects.filter(project=p, owner_id=membership_id, closed=False).exists():
        raise invalid(("membership_id", "owns_open_risks"))  # D-9: risk owners are members
    if Task.objects.filter(project=p, assignee_id=membership_id, status__in=OPEN_TASK).exists():
        raise invalid(("membership_id", "has_open_tasks"))
    ProjectMember.objects.filter(project=p, membership_id=membership_id).delete()
    audit.record("delivery.member.removed", "project", p.id, {"membership_id": str(membership_id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_project(actor, p.id)


def set_budget(actor: Actor, project_id: uuid.UUID, lines: Sequence[Mapping[str, Any]]) -> ProjectView:
    p = _locked(actor, project_id)
    try:
        wanted = {uuid.UUID(str(line["job_role_id"])): int(line["minutes"]) for line in lines}
    except (KeyError, TypeError, ValueError):
        raise invalid(("budget", "invalid")) from None
    if any(m < 0 or m > 10_000_000 for m in wanted.values()):
        raise invalid(("budget", "invalid"))
    known = {r.id for r in catalogue.list_job_roles()}
    if set(wanted) - known:
        raise invalid(("budget", "unknown_job_role"))
    BudgetLine.objects.filter(project=p).delete()
    BudgetLine.objects.bulk_create([BudgetLine(project=p, job_role_id=r, minutes=m) for r, m in wanted.items() if m])
    audit.record("delivery.budget.set", "project", p.id, {"lines": len(wanted)}, actor_id=actor.identity_id)
    return get_project(actor, p.id)


def save_milestone(actor: Actor, project_id: uuid.UUID, milestone_id: uuid.UUID | None,
                   data: Mapping[str, Any]) -> ProjectView:  # fmt: skip
    p = _locked(actor, project_id)
    row = Milestone(project=p) if milestone_id is None else Milestone.objects.filter(project=p, id=milestone_id).first()
    if row is None:
        raise Problem("not_found")
    if "title" in data or milestone_id is None:
        title = str(data.get("title") or "").strip()[:200]
        if not title:
            raise invalid(("title", "required"))
        row.title = title
    if "due_date" in data or milestone_id is None:
        due = _date(data, "due_date")
        assert due is not None
        row.due_date = due
    if "done" in data:
        row.done, row.done_at = bool(data["done"]), (clock.now() if data["done"] else None)
    row.save()
    audit.record("delivery.milestone.saved", "project", p.id, {"milestone_id": str(row.id), "done": row.done},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_project(actor, p.id)


def save_risk(actor: Actor, project_id: uuid.UUID, risk_id: uuid.UUID | None, data: Mapping[str, Any]) -> ProjectView:
    """D-9: the risk's owner must be a member of the project."""
    p = _locked(actor, project_id)
    row = Risk(project=p) if risk_id is None else Risk.objects.filter(project=p, id=risk_id).first()
    if row is None:
        raise Problem("not_found")
    if "title" in data or risk_id is None:
        title = str(data.get("title") or "").strip()[:200]
        if not title:
            raise invalid(("title", "required"))
        row.title = title
    if "severity" in data:
        if data["severity"] not in SEVERITIES:
            raise invalid(("severity", "invalid_choice"))
        row.severity = data["severity"]
    if "mitigation" in data:
        row.mitigation = str(data["mitigation"] or "")[:5000]
    if "owner_id" in data or risk_id is None:
        try:
            owner = uuid.UUID(str(data.get("owner_id")))
        except ValueError:
            raise invalid(("owner_id", "required")) from None
        if not ProjectMember.objects.filter(project=p, membership_id=owner).exists():
            raise invalid(("owner_id", "owner_not_member"))  # D-9
        row.owner_id = owner
    if "closed" in data:
        row.closed = bool(data["closed"])
    row.save()
    audit.record("delivery.risk.saved", "project", p.id, {"risk_id": str(row.id), "severity": row.severity},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_project(actor, p.id)
