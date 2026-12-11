"""Delivery records from the legacy platform (FR-MIG-01; ADR-0051), loaded as they were into a new organization:
project templates, deliverable types, projects with their members, milestones and risks, tasks with their
dependencies, deliverables with their version and its review, and campaigns.

Nothing here re-runs the product's workflows: an imported project does not build its template's phases and tasks, a
done task has no quality approval to show and a deliverable's decision is the legacy review's. A project is billable
only with an imported agreement of the same client (L-11); the database's own rules hold for everything else (dates,
task assignees, nobody reviewing their own work). A record that cannot exist without another one that was not
imported (its project, its client) is kept aside and reported. The importer (contexts.migration) calls it inside the
organization's tenant context, after the commercial records, and audits the import.
"""

import re
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from contexts.commercial.application import agreements as commercial
from contexts.iam import directory
from contexts.org.application import queries as org
from kernel import clock
from kernel.ids import uuid7

from ..domain.rules import (
    CAMPAIGN_STATUSES,
    DELIVERABLE_STATUSES,
    PRIORITIES,
    PROJECT_STATUSES,
    SEVERITIES,
    TASK_STATUSES,
    creates_cycle,
)
from ..infrastructure.models import (
    Campaign,
    Deliverable,
    DeliverableType,
    DeliverableVersion,
    Milestone,
    Project,
    ProjectMember,
    ProjectTemplate,
    Risk,
    Task,
    TaskDependency,
)
from ..policies import PROJECTS_MANAGE

PROJECTS, TASKS, DELIVERABLES, CAMPAIGNS = (
    "delivery.projects",
    "delivery.tasks",
    "delivery.deliverables",
    "results.campaigns",
)
MEMBERS, MILESTONES, RISKS = "delivery.project_members", "delivery.milestones", "delivery.risks"
DEPENDENCIES = "delivery.task_dependencies"
BILLED = ("approved", "active", "ended", "terminated")  # an agreement that was approved at some time
ASSIGNED = ("to_do", "in_progress", "in_review")  # open states that need an assignee


@dataclass(frozen=True)
class TemplateIn:
    id: uuid.UUID
    name_en: str
    phases: tuple[str, ...]  # the legacy workflow's steps


@dataclass(frozen=True)
class TypeIn:
    id: uuid.UUID
    name_en: str
    fields: tuple[str, ...]  # the labels of its required fields


@dataclass(frozen=True)
class MemberIn:
    id: uuid.UUID
    membership_id: uuid.UUID
    responsibility: str


@dataclass(frozen=True)
class MilestoneIn:
    id: uuid.UUID
    title: str
    due_date: date | None
    done: bool


@dataclass(frozen=True)
class RiskIn:
    id: uuid.UUID
    title: str
    severity: str
    mitigation: str
    owner_id: uuid.UUID | None
    closed: bool
    created_at: datetime | None = None


@dataclass(frozen=True)
class ProjectIn:
    id: uuid.UUID
    name: str
    company_id: uuid.UUID | None
    agreement_id: uuid.UUID | None
    manager_id: uuid.UUID
    template_id: uuid.UUID | None
    start_date: date
    due_date: date | None
    status: str
    description: str
    members: tuple[MemberIn, ...] = ()
    milestones: tuple[MilestoneIn, ...] = ()
    risks: tuple[RiskIn, ...] = ()
    created_at: datetime | None = None


@dataclass(frozen=True)
class TaskIn:
    id: uuid.UUID
    project_id: uuid.UUID | None
    title: str
    description: str
    assignee_id: uuid.UUID | None
    team_id: uuid.UUID | None
    assigned_by_id: uuid.UUID | None
    due_date: date | None
    estimate_minutes: int
    priority: str
    status: str
    position: int


@dataclass(frozen=True)
class ReviewIn:
    reviewer_id: uuid.UUID | None
    comment: str
    decided_at: datetime | None


@dataclass(frozen=True)
class DeliverableIn:
    id: uuid.UUID
    project_id: uuid.UUID
    task_id: uuid.UUID | None
    type_name: str
    title: str
    contributor_id: uuid.UUID | None
    values: Mapping[str, str]  # field label -> value
    status: str
    link: str
    note: str
    review: ReviewIn | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class CampaignIn:
    id: uuid.UUID
    company_id: uuid.UUID
    project_id: uuid.UUID | None
    name: str
    channels: tuple[str, ...]
    objective: str
    start_date: date
    end_date: date
    status: str
    extension_reason: str
    media_budget_minor: int
    currency: str


@dataclass(frozen=True)
class Records:
    templates: tuple[TemplateIn, ...] = ()
    types: tuple[TypeIn, ...] = ()
    projects: tuple[ProjectIn, ...] = ()
    tasks: tuple[TaskIn, ...] = ()
    dependencies: tuple[tuple[uuid.UUID, uuid.UUID, uuid.UUID], ...] = ()  # (id, task, depends on)
    deliverables: tuple[DeliverableIn, ...] = ()
    campaigns: tuple[CampaignIn, ...] = ()


@dataclass(frozen=True)
class Aside:
    entity: str
    id: uuid.UUID
    reason: str


@dataclass
class Loaded:
    counts: dict[str, int] = field(default_factory=dict)
    aside: list[Aside] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    billable: set[uuid.UUID] = field(default_factory=set)  # projects
    tasks: dict[uuid.UUID, uuid.UUID | None] = field(default_factory=dict)  # task -> its project

    def kept_aside(self, entity: str) -> set[uuid.UUID]:
        return {a.id for a in self.aside if a.entity == entity}


def field_key(label: str) -> str:
    """A workflow field's key from its legacy label: "Brand voice" -> "brand_voice"."""
    key = re.sub(r"[^0-9a-z]+", "_", label.lower()).strip("_")[:40].rstrip("_") or "field"
    return f"f_{key}"[:40] if key[0].isdigit() else key


def _fields(labels: Iterable[str], *, required: bool, taken: set[str]) -> list[dict[str, object]]:
    out = []
    for label in labels:
        key = field_key(label)
        if key in taken or not label.strip():
            continue
        taken.add(key)
        out.append({"key": key, "label_en": label.strip()[:120], "label_ar": "", "kind": "long_text",
                    "required": required, "choices": []})  # fmt: skip
    return out


def _projects(records: Records, out: Loaded, *, by: uuid.UUID, companies: set[uuid.UUID]) -> set[uuid.UUID]:
    """Projects with their members, milestones and risks; the ids of those loaded."""
    managers = {p.manager_id for p in records.projects}
    homes = org.home_units(managers)
    may_manage = directory.holders_of_permission(PROJECTS_MANAGE, list(managers))
    templates = {t.id for t in records.templates}
    numbers: Counter[int] = Counter()
    loaded: set[uuid.UUID] = set()
    unbilled, early, unmanaged = [], 0, set()
    for p in sorted(records.projects, key=lambda p: (p.start_date, p.created_at or clock.now(), str(p.id))):
        if p.company_id is not None and p.company_id not in companies:
            out.aside.append(Aside(PROJECTS, p.id, "its client was not imported"))
            out.aside.extend(Aside(e, r.id, "its project was kept aside")
                             for e, rows in ((MEMBERS, p.members), (MILESTONES, p.milestones), (RISKS, p.risks))
                             for r in rows)  # fmt: skip
            continue
        agreement = commercial.status_of(p.agreement_id) if p.agreement_id else None
        billable = agreement is not None and agreement[0] in BILLED and agreement[1] == p.company_id
        if p.agreement_id and not billable:
            unbilled.append(p.name)
        due = p.due_date or p.start_date + timedelta(days=30)
        if due < p.start_date:
            early += 1
            due = p.start_date
        numbers[p.start_date.year] += 1
        if p.manager_id not in may_manage:
            unmanaged.add(p.manager_id)
        status = p.status if p.status in PROJECT_STATUSES else "active"
        Project(
            id=p.id, number=f"PJ-{p.start_date.year}-{numbers[p.start_date.year]:04d}", name=p.name.strip()[:200],
            company_id=p.company_id, agreement_id=p.agreement_id if billable else None, billable=billable,
            manager_id=p.manager_id, owning_unit_id=homes.get(p.manager_id),
            template_id=p.template_id if p.template_id in templates else None, start_date=p.start_date, due_date=due,
            status=status, description=p.description[:5000], created_by_id=by, created_at=p.created_at or clock.now(),
        ).save(force_insert=True)  # fmt: skip
        loaded.add(p.id)
        if billable:
            out.billable.add(p.id)
        members: dict[uuid.UUID, ProjectMember] = {}
        for m in p.members:
            if m.membership_id in members:
                out.aside.append(Aside(MEMBERS, m.id, "the person is already a member of the project"))
                continue
            members[m.membership_id] = ProjectMember(id=m.id, project_id=p.id, membership_id=m.membership_id,
                                                     responsibility=m.responsibility[:200])  # fmt: skip
        extra = {r.owner_id: "Risk owner" for r in p.risks if r.owner_id} | {p.manager_id: "Project manager"}
        for membership, why in extra.items():
            members.setdefault(membership, ProjectMember(id=uuid7(), project_id=p.id, membership_id=membership,
                                                         responsibility=why))  # fmt: skip
        ProjectMember.objects.bulk_create(members.values())
        Milestone.objects.bulk_create([
            Milestone(id=m.id, project_id=p.id, title=m.title.strip()[:200] or "Milestone", due_date=m.due_date or due,
                      done=m.done)
            for m in p.milestones
        ])  # fmt: skip
        Risk.objects.bulk_create([
            Risk(id=r.id, project_id=p.id, title=r.title.strip()[:200] or "Risk",
                 severity=r.severity if r.severity in SEVERITIES else "medium", mitigation=r.mitigation,
                 owner_id=r.owner_id or p.manager_id, closed=r.closed, created_at=r.created_at or clock.now())
            for r in p.risks
        ])  # fmt: skip
    if unbilled:
        out.notes.append(f"{len(unbilled)} projects were imported as not billable: their agreement was not imported, "
                         f"never approved or of another client ({', '.join(sorted(unbilled)[:5])})")  # fmt: skip
    if early:
        out.notes.append(f"{early} projects had a deadline before their start: imported due on their start date")
    if unmanaged:
        out.notes.append(f"{len(unmanaged)} project managers cannot manage projects with their imported role: give "
                         "them a role that can, or change the project's manager")  # fmt: skip
    return loaded


def _tasks(records: Records, out: Loaded, *, by: uuid.UUID, projects: set[uuid.UUID]) -> None:
    homes = org.home_units({t.assignee_id for t in records.tasks})
    rows, unassigned, waiting = [], 0, 0
    for t in records.tasks:
        if t.project_id is not None and t.project_id not in projects:
            out.aside.append(Aside(TASKS, t.id, "its project was not imported"))
            continue
        status = t.status if t.status in TASK_STATUSES else "to_do"
        if status == "in_review":  # the quality approval is a request in Northstar: the assignee sends it again
            status, waiting = "in_progress", waiting + 1
        if status in ASSIGNED and t.assignee_id is None:
            status, unassigned = "backlog", unassigned + 1
        rows.append(Task(
            id=t.id, project_id=t.project_id, title=t.title.strip()[:300] or "Task", description=t.description,
            assignee_id=t.assignee_id, team_id=t.team_id or (homes.get(t.assignee_id) if t.assignee_id else None),
            due_date=t.due_date, estimate_minutes=max(t.estimate_minutes, 0),
            priority=t.priority if t.priority in PRIORITIES else "medium", status=status, position=t.position,
            assigned_by_id=t.assigned_by_id if t.assignee_id else None, created_by_id=by,
        ))  # fmt: skip
        out.tasks[t.id] = t.project_id
    Task.objects.bulk_create(rows, batch_size=1000)
    if unassigned:
        out.notes.append(f"{unassigned} open tasks had nobody assigned: imported in the backlog")
    if waiting:
        out.notes.append(f"{waiting} tasks were waiting for the quality approval in the legacy platform: imported in "
                         "progress; their assignees send them for approval again")  # fmt: skip
    edges: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    links = []
    for dep_id, task, depends_on in records.dependencies:
        project = out.tasks.get(task)
        if (project is None or out.tasks.get(depends_on) != project or task not in out.tasks
                or creates_cycle(task, depends_on, edges)):  # fmt: skip
            out.aside.append(Aside(DEPENDENCIES, dep_id, "not between two imported tasks of one project, or a loop"))
            continue
        edges[task].append(depends_on)
        links.append(TaskDependency(id=dep_id, task_id=task, depends_on_id=depends_on))
    TaskDependency.objects.bulk_create(links)


def _deliverables(
    records: Records, out: Loaded, *, projects: set[uuid.UUID], managers: Mapping[uuid.UUID, uuid.UUID]
) -> None:
    types: dict[str, DeliverableType] = {}
    for t in records.types:
        row = DeliverableType(id=t.id, name_en=t.name_en.strip()[:120] or "Deliverable",
                              fields=_fields(t.fields, required=True, taken=set()))  # fmt: skip
        row.save(force_insert=True)
        types.setdefault(row.name_en.casefold(), row)
    created, widened, self_reviewed, waiting = [], set(), 0, 0
    for d in records.deliverables:
        if d.project_id not in projects:
            out.aside.append(Aside(DELIVERABLES, d.id, "its project was not imported"))
            continue
        name = d.type_name.strip()[:120] or "Deliverable"
        dtype = types.get(name.casefold())
        if dtype is None:
            dtype = types[name.casefold()] = DeliverableType(id=uuid7(), name_en=name, fields=[])
            dtype.save(force_insert=True)
            created.append(name)
        keys = {str(f["key"]) for f in dtype.fields}
        added = _fields(d.values, required=False, taken=keys)
        if added:
            dtype.fields = [*dtype.fields, *added]
            dtype.save(update_fields=["fields"])
            widened.add(dtype.name_en)
        status = d.status if d.status in DELIVERABLE_STATUSES else "draft"
        if status == "in_review":  # a review is decided through its approval request: the contributor submits again
            status, waiting = "draft", waiting + 1
        contributor = d.contributor_id or managers[d.project_id]
        reviewer = d.review.reviewer_id if d.review else None
        if reviewer is not None and reviewer == contributor:
            reviewer, self_reviewed = None, self_reviewed + 1
        decided = status in ("approved", "changes_requested")
        created_at = d.created_at or clock.now()
        Deliverable(
            id=d.id, project_id=d.project_id,
            task_id=d.task_id if d.task_id is not None and out.tasks.get(d.task_id) == d.project_id else None,
            deliverable_type=dtype, title=d.title.strip()[:300] or "Deliverable", contributor_id=contributor,
            values={field_key(k): str(v) for k, v in d.values.items() if str(v).strip()}, status=status,
            current_version=2 if status == "changes_requested" else 1, created_at=created_at,
        ).save(force_insert=True)  # fmt: skip
        DeliverableVersion(
            deliverable_id=d.id, number=1, link=d.link[:1000] if d.link.startswith(("https://", "http://")) else "",
            note=d.note[:5000], submitted_by_id=contributor if decided else None,
            submitted_at=created_at if decided else None, decision=status if decided else "",
            reviewer_id=reviewer if decided else None, review_comment=d.review.comment[:5000] if d.review and decided
            else "", decided_at=((d.review.decided_at if d.review else None) or created_at) if decided else None,
        ).save(force_insert=True)  # fmt: skip
        if status == "changes_requested":  # the work goes on in the next version, as in Northstar
            DeliverableVersion(deliverable_id=d.id, number=2).save(force_insert=True)
    if waiting:
        out.notes.append(f"{waiting} deliverables were waiting for review in the legacy platform: imported as drafts "
                         "with their link; their contributors submit them for review again")  # fmt: skip
    if created:
        out.notes.append(f"deliverable types created for the kinds the legacy deliverables named: "
                         f"{', '.join(sorted(created))}; add their workflow fields")  # fmt: skip
    if widened:
        out.notes.append(
            f"fields the legacy deliverables filled were added as optional to: {', '.join(sorted(widened))}"
        )
    if self_reviewed:
        out.notes.append(f"{self_reviewed} deliverables were reviewed by their own contributor in the legacy platform: "
                         "imported with the decision and no reviewer")  # fmt: skip


def _campaigns(records: Records, out: Loaded, *, companies: set[uuid.UUID], projects: set[uuid.UUID],
               migration_date: date) -> None:  # fmt: skip
    rows, stretched = [], 0
    for c in records.campaigns:
        if c.company_id not in companies:
            out.aside.append(Aside(CAMPAIGNS, c.id, "its client was not imported"))
            continue
        end = max(c.end_date, c.start_date)
        stretched += end != c.end_date
        status = c.status if c.status in CAMPAIGN_STATUSES else "ended"
        reason = c.extension_reason
        if status == "active" and end < migration_date and not reason.strip():
            reason = f"Still active in the legacy platform on {migration_date.isoformat()}"
        rows.append(Campaign(
            id=c.id, company_id=c.company_id, project_id=c.project_id if c.project_id in projects else None,
            name=c.name.strip()[:200] or "Campaign", channels=list(c.channels), objective=c.objective[:300],
            start_date=c.start_date, end_date=end, status=status, extension_reason=reason,
            media_budget_minor=max(c.media_budget_minor, 0), currency=c.currency,
        ))  # fmt: skip
    Campaign.objects.bulk_create(rows)
    if stretched:
        out.notes.append(f"{stretched} campaigns ended before they started: imported ending on their start date")


def load(records: Records, *, by: uuid.UUID, companies: set[uuid.UUID], migration_date: date) -> Loaded:
    out = Loaded()
    ProjectTemplate.objects.bulk_create([
        ProjectTemplate(id=t.id, name_en=t.name_en.strip()[:200] or "Template",
                        phases=[{"name_en": step.strip()[:200], "name_ar": "", "tasks": []}
                                for step in t.phases if step.strip()])
        for t in records.templates
    ])  # fmt: skip
    projects = _projects(records, out, by=by, companies=companies)
    _tasks(records, out, by=by, projects=projects)
    managers = {p.id: p.manager_id for p in records.projects}
    _deliverables(records, out, projects=projects, managers=managers)
    _campaigns(records, out, companies=companies, projects=projects, migration_date=migration_date)
    out.counts = {
        "project_templates": ProjectTemplate.objects.count(), "deliverable_types": DeliverableType.objects.count(),
        "projects": Project.objects.count(), "project_members": ProjectMember.objects.count(),
        "milestones": Milestone.objects.count(), "risks": Risk.objects.count(), "tasks": Task.objects.count(),
        "task_dependencies": TaskDependency.objects.count(), "deliverables": Deliverable.objects.count(),
        "campaigns": Campaign.objects.count(),
    }  # fmt: skip
    return out


def present(ids: Mapping[str, Iterable[uuid.UUID]]) -> dict[str, int]:
    """For the post-load reconciliation: how many of these legacy records are in Northstar, by interchange entity."""
    models = {
        "delivery.project_templates": ProjectTemplate, "delivery.deliverable_types": DeliverableType,
        PROJECTS: Project, MEMBERS: ProjectMember, MILESTONES: Milestone, RISKS: Risk, TASKS: Task,
        DEPENDENCIES: TaskDependency, DELIVERABLES: Deliverable, CAMPAIGNS: Campaign,
    }  # fmt: skip
    return {e: models[e].objects.filter(id__in=list(wanted)).count() for e, wanted in ids.items() if e in models}
