"""Part 5c of the import (FR-MIG-01; ADR-0051): what the interchange's delivery and time records become, before
anything is written. The delivery and resourcing contexts' legacy loaders load them; a record they cannot load is kept
aside with the importer's other held records.

What the legacy kept and Northstar has no field for is added to the record's description or note ("From the legacy
platform: …"). Two legacy amounts have no place in Northstar yet and are kept aside as they were, so the
reconciliation still finds them: each project's money budget (Northstar budgets hours by job role) and each campaign's
media spend and results (FR-RES, R2).
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from contexts.delivery.application import legacy as delivery_legacy
from contexts.resourcing.application import legacy as time_legacy

from ..domain import interchange as ic
from .reading import Interchange
from .reading import date_or_none as _date
from .reading import note as _note
from .reading import uuid_or_none as _uuid

Row = dict[str, Any]
FROM_LEGACY = "From the legacy platform:"
BUDGETS, RESULTS = "delivery.project_budgets", "results.campaign_results"  # kept aside beside the loaded record


@dataclass
class WorkPlan:
    delivery: delivery_legacy.Records
    sheets: tuple[time_legacy.SheetIn, ...]
    entries: tuple[time_legacy.EntryIn, ...]
    details: list[tuple[str, Row]]  # what a loaded record keeps aside beside it (budgets, campaign results)
    aside: list[delivery_legacy.Aside]  # records that cannot be loaded (nobody to give them to)
    rows: dict[tuple[str, uuid.UUID], Row] = field(default_factory=dict)  # to keep aside what does not load
    ids: dict[str, set[uuid.UUID]] = field(default_factory=dict)  # the interchange's records, by entity


def _with_legacy(text: Any, *extras: str) -> str:
    kept = "; ".join(e for e in extras if e)
    base = str(text or "").strip()
    return f"{base}\n\n{FROM_LEGACY} {kept}".strip() if kept else base


def _when(value: Any) -> datetime | None:
    if not value:
        return None
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return moment if moment.tzinfo else None


def _hours(minutes: Any) -> str:
    return f"{int(minutes or 0) / 60:g} hours"


def plan_work(
    src: Interchange, *, by: uuid.UUID, member_of_profile: dict[str, uuid.UUID], unit_ids: set[uuid.UUID],
    migration_date: date, review: list[dict[str, Any]],
) -> WorkPlan:  # fmt: skip
    rows: dict[tuple[str, uuid.UUID], Row] = {}
    aside: list[delivery_legacy.Aside] = []
    ids: dict[str, set[uuid.UUID]] = defaultdict(set)
    mapped: Counter[str] = Counter()

    def keep(entity: str, row: Row) -> uuid.UUID:
        record_id = uuid.UUID(str(row["id"]))
        rows[(entity, record_id)] = row
        ids[entity].add(record_id)
        return record_id

    def member(profile: Any) -> uuid.UUID | None:
        return member_of_profile.get(str(profile or ""))

    templates = tuple(
        delivery_legacy.TemplateIn(keep("delivery.project_templates", r), str(r.get("name_en") or ""),
                                   tuple(str(s) for s in r.get("milestones") or []))
        for r in src.entity("delivery.project_templates")
    )  # fmt: skip
    if described := sum(bool(r.get("description_en")) for r in src.entity("delivery.project_templates")):
        _note(review, "delivery.project_templates", "confirm",
              f"{described} project template descriptions were not imported (Northstar templates have none); their "
              "workflow steps are the templates' phases")  # fmt: skip
    types = tuple(
        delivery_legacy.TypeIn(keep("delivery.deliverable_types", r), str(r.get("name_en") or ""),
                               tuple(str(f) for f in r.get("required_fields") or []))
        for r in src.entity("delivery.deliverable_types")
    )  # fmt: skip

    by_project: dict[str, dict[str, list[Row]]] = defaultdict(lambda: defaultdict(list))
    for entity in ("delivery.project_members", "delivery.milestones", "delivery.risks"):
        for r in src.entity(entity):
            by_project[str(r.get("project_id") or "")][entity].append(r)
    projects, details, nobody = [], [], 0
    for r in src.entity("delivery.projects"):
        record_id = keep("delivery.projects", r)
        status = ic.PROJECT_STATUSES.get(str(r.get("status") or "").lower())
        if status is None or status != str(r.get("status") or "").lower():
            mapped[f"project status {r.get('status')!r} imported as {status or 'active'}"] += 1
        manager = member(r.get("manager_profile_id"))
        nobody += manager is None
        parts = by_project[str(record_id)]
        members = []
        for m in parts["delivery.project_members"]:
            who = member(m.get("employee_profile_id"))
            record = keep("delivery.project_members", m)
            if who is None:
                aside.append(delivery_legacy.Aside("delivery.project_members", record, "the person was not imported"))
                continue
            capabilities = ", ".join(str(c) for c in m.get("capabilities") or [])
            responsibility = str(m.get("responsibility") or "")
            members.append(
                delivery_legacy.MemberIn(
                    record, who, f"{responsibility} ({capabilities})".strip() if capabilities else responsibility
                )
            )
        milestones = [
            delivery_legacy.MilestoneIn(keep("delivery.milestones", m), str(m.get("title") or ""), _date(m.get("due")),
                                        str(m.get("status") or "").lower() in ic.MILESTONE_DONE)
            for m in parts["delivery.milestones"]
        ]  # fmt: skip
        risks = []
        for k in parts["delivery.risks"]:
            severity = ic.SEVERITIES.get(str(k.get("severity") or "").lower())
            if severity is None or severity != str(k.get("severity") or "").lower():
                mapped[f"risk severity {k.get('severity')!r} imported as {severity or 'medium'}"] += 1
            risks.append(delivery_legacy.RiskIn(
                keep("delivery.risks", k), str(k.get("title") or ""), severity or "medium",
                str(k.get("mitigation") or ""), member(k.get("owner_profile_id")),
                str(k.get("status") or "").lower() in ic.RISK_CLOSED,
            ))  # fmt: skip
        projects.append(delivery_legacy.ProjectIn(
            record_id, str(r.get("name") or ""), _uuid(r.get("company_id")), _uuid(r.get("agreement_id")),
            manager or by, _uuid(r.get("template_id")), _date(r.get("start_date")) or migration_date,
            _date(r.get("deadline")), status or "active",
            _with_legacy("\n\n".join(str(t) for t in (r.get("notes"), r.get("results")) if t),
                         f"priority {r['priority']}" if r.get("priority") else "",
                         f"estimate {_hours(r['estimated_minutes'])}" if r.get("estimated_minutes") else ""),
            tuple(members), tuple(milestones), tuple(risks), _when(r.get("created_at")),
        ))  # fmt: skip
        details.append((BUDGETS, {
            "id": str(record_id), "project_id": str(record_id), "budget_minor": int(r.get("budget_minor") or 0),
            "currency": r.get("currency"), "estimated_minutes": r.get("estimated_minutes"), "legacy": r.get("legacy"),
        }))  # fmt: skip
    if details:
        _note(review, "delivery.projects", "confirm",
              f"{len(details)} legacy project budgets in money are kept aside: Northstar budgets a project in hours by "
              "job role; set each project's budget")  # fmt: skip

    tasks, positions = [], Counter[str]()
    for r in src.entity("delivery.tasks"):
        legacy_status = str(r.get("status") or "").lower()
        status = ic.TASK_STATUSES.get(legacy_status)
        if status is None or status.replace("_", "") != legacy_status.replace("_", ""):
            mapped[f"task status {r.get('status')!r} imported as {status or 'to_do'}"] += 1
        team = _uuid(r.get("team_id"))
        skills = ", ".join(str(s) for s in r.get("required_skills") or [])
        extras = (
            f"status {legacy_status.replace('_', ' ')}" if status and legacy_status in ("blocked", "changes_requested")
            else "",
            "approved" if r.get("approved") else "",
            f"complexity {r['complexity']}" if r.get("complexity") is not None else "",
            f"quality score {r['quality_score']:g}" if isinstance(r.get("quality_score"), int | float) else "",
            f"actual {_hours(r['legacy_actual_minutes'])}" if r.get("legacy_actual_minutes") else "",
            f"delay: {r['delay_context']}" if r.get("delay_context") else "",
            f"required skills {skills}" if skills else "",
        )  # fmt: skip
        project = _uuid(r.get("project_id"))
        positions[str(project)] += 1
        tasks.append(delivery_legacy.TaskIn(
            keep("delivery.tasks", r), project, str(r.get("title") or ""), _with_legacy("", *extras),
            member(r.get("assignee_profile_id")), team if team in unit_ids else None,
            member(r.get("assigned_by_profile_id")), _date(r.get("due_date")), int(r.get("estimate_minutes") or 0),
            str(r.get("priority") or "").lower(), status or "to_do",
            positions[str(project)],
        ))  # fmt: skip
    dependencies = tuple(
        (keep("delivery.task_dependencies", r), _uuid(r.get("task_id")) or uuid.UUID(int=0),
         _uuid(r.get("depends_on_task_id")) or uuid.UUID(int=0))
        for r in src.entity("delivery.task_dependencies")
    )  # fmt: skip

    reviews: dict[str, list[Row]] = defaultdict(list)
    for r in src.entity("delivery.deliverable_reviews"):
        reviews[str(r.get("deliverable_id") or "")].append(r)
    deliverables = []
    for r in src.entity("delivery.deliverables"):
        record_id = keep("delivery.deliverables", r)
        legacy_status = str(r.get("status") or "").lower()
        status = ic.DELIVERABLE_STATUSES.get(legacy_status)
        if status is None:
            mapped[f"deliverable status {r.get('status')!r} imported as draft"] += 1
        history = sorted(reviews.get(str(record_id), []), key=lambda v: str(v.get("created_at") or ""))
        last = history[-1] if history else None
        note = _with_legacy(
            r.get("brief"),
            f"publish at {str(r['publish_at']).replace('T', ' ')}" if r.get("publish_at") else "",
            f"quality score {r['quality_score']:g}" if isinstance(r.get("quality_score"), int | float) else "",
            f"legacy version {r['version']}" if r.get("version") else "",
            f"revisions {r['revisions']}" if r.get("revisions") else "",
        )
        deliverables.append(delivery_legacy.DeliverableIn(
            record_id, _uuid(r.get("project_id")) or uuid.UUID(int=0), _uuid(r.get("task_id")),
            str(r.get("type_name") or ""), str(r.get("title") or ""), member(r.get("contributor_profile_id")),
            {str(k): str(v) for k, v in (r.get("content_data") or {}).items() if v is not None}, status or "draft",
            str(r.get("asset_url") or ""), note,
            delivery_legacy.ReviewIn(member(last.get("reviewer_profile_id")), str(last.get("comment") or ""),
                                     _when(last.get("created_at"))) if last else None,
            _when(r.get("created_at")),
        ))  # fmt: skip
    if n_reviews := sum(len(v) for v in reviews.values()):
        _note(review, "delivery.deliverable_reviews", "confirm",
              f"{n_reviews} legacy deliverable reviews are kept aside as they were: a reviewed deliverable shows its "
              "last one")  # fmt: skip

    campaigns, results = [], []
    for r in src.entity("results.campaigns"):
        record_id = keep("results.campaigns", r)
        status = ic.CAMPAIGN_STATUSES.get(str(r.get("status") or "").lower())
        if status is None or status != str(r.get("status") or "").lower():
            mapped[f"campaign status {r.get('status')!r} imported as {status or 'ended'}"] += 1
        start = _date(r.get("start_date")) or migration_date
        campaigns.append(delivery_legacy.CampaignIn(
            record_id, _uuid(r.get("company_id")) or uuid.UUID(int=0), _uuid(r.get("project_id")),
            str(r.get("name") or ""), (str(r["channel"]),) if r.get("channel") else (), str(r.get("objective") or ""),
            start, _date(r.get("end_date")) or start, status or "ended", str(r.get("extension_reason") or ""),
            int(r.get("media_budget_minor") or 0), str(r.get("currency") or ""),
        ))  # fmt: skip
        results.append((RESULTS, {
            "id": str(record_id), "campaign_id": str(record_id), "currency": r.get("currency"),
            "media_spend_minor": int(r.get("media_spend_minor") or 0), "legacy_metrics": r.get("legacy_metrics"),
            "legacy": r.get("legacy"),
        }))  # fmt: skip
    if results:
        _note(review, "results.campaigns", "confirm",
              f"{len(results)} campaigns' media spend and results are kept aside, as they were: Northstar records "
              "campaign results from R2")  # fmt: skip

    sheets = []
    for r in src.entity("resourcing.timesheets"):
        record_id = keep("resourcing.timesheets", r)
        who = member(r.get("employee_profile_id"))
        if who is None:
            aside.append(delivery_legacy.Aside("resourcing.timesheets", record_id, "the person was not imported"))
            continue
        sheets.append(time_legacy.SheetIn(record_id, who, _date(r.get("week_start")) or migration_date,
                                          str(r.get("approval_note") or "")))  # fmt: skip
    entries = []
    for r in src.entity("resourcing.time_entries"):
        record_id = keep("resourcing.time_entries", r)
        who = member(r.get("employee_profile_id"))
        if who is None:
            aside.append(delivery_legacy.Aside("resourcing.time_entries", record_id, "the person was not imported"))
            continue
        entries.append(time_legacy.EntryIn(
            record_id, _uuid(r.get("timesheet_id")) or uuid.UUID(int=0), who,
            _uuid(r.get("task_id")), _date(r.get("work_date")) or migration_date, int(r.get("minutes") or 0),
            bool(r.get("billable")), str(r.get("notes") or ""),
        ))  # fmt: skip
    if sheets:
        _note(review, "resourcing.timesheets", "confirm",
              f"{len(sheets)} legacy weeks of time are imported approved: the legacy platform had no timesheet "
              "approval")  # fmt: skip
    if nobody:
        _note(
            review,
            "delivery.projects",
            "confirm",
            f"{nobody} projects had no manager among the imported people: the importing owner manages them",
        )
    for detail, n in sorted(mapped.items()):
        _note(review, "delivery", "confirm", f"{detail} ({n} records)")

    records = delivery_legacy.Records(
        templates=templates, types=types, projects=tuple(projects), tasks=tuple(tasks), dependencies=dependencies,
        deliverables=tuple(deliverables), campaigns=tuple(campaigns),
    )  # fmt: skip
    return WorkPlan(records, tuple(sheets), tuple(entries), [*details, *results], aside, rows, dict(ids))
