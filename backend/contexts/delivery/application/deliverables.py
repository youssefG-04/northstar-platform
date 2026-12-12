"""Deliverables and internal review (FR-DEL-03; D-6, D-7).

- Types belong to a department and carry the brief fields their workflow requires (D-7): a submission with an empty
  required field is refused, naming the fields.
- Each submission is a version, with a file (uploaded in the "delivery.deliverables" file context) or a link.
- D-6: someone other than the contributor reviews the exact version, with a comment either way (approvals engine;
  a database check also refuses a self-review). Changes requested open the next version.
- An approved version can go to the client, who decides that exact version in the portal (client_reviews.py).
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from contexts.approvals.application import engine as approvals
from contexts.files import services as files
from contexts.files.access import ContextPolicy, register
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.rules import FieldSpec, RuleError, check_field_specs, missing_fields
from ..infrastructure.models import Deliverable, DeliverableType, DeliverableVersion, Project, ProjectMember, Task
from ..policies import PROJECTS_READ, TASKS_ASSIGN, TASKS_WORK
from .projects import invalid
from .tasks import QUALITY_REQUEST

REVIEW_REQUEST = "deliverable_review"
FILE_CONTEXT = "delivery.deliverables"


# types (D-7) -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TypeView:
    id: uuid.UUID
    name_en: str
    name_ar: str
    unit_id: uuid.UUID | None
    fields: list[dict[str, Any]]
    archived: bool


def list_types() -> list[TypeView]:
    return [TypeView(t.id, t.name_en, t.name_ar, t.unit_id, t.fields, t.archived_at is not None)
            for t in DeliverableType.objects.order_by("name_en", "name_ar")]  # fmt: skip


def save_type(actor: Actor, type_id: uuid.UUID | None, data: Mapping[str, Any]) -> TypeView:
    names = (str(data.get("name_en") or "").strip()[:120], str(data.get("name_ar") or "").strip()[:120])
    if not any(names):
        raise invalid(("name_en", "name_required"))
    raw: Sequence[Mapping[str, Any]] = data.get("fields") or []
    try:
        check_field_specs(raw)
    except RuleError as exc:
        raise invalid(("fields", str(exc))) from None
    row = DeliverableType() if type_id is None else DeliverableType.objects.filter(id=type_id).first()
    if row is None:
        raise Problem("not_found")
    row.name_en, row.name_ar = names
    row.unit_id = uuid.UUID(str(data["unit_id"])) if data.get("unit_id") else None
    row.fields = [
        {"key": str(f["key"]), "label_en": str(f.get("label_en") or "")[:120],
         "label_ar": str(f.get("label_ar") or "")[:120], "kind": str(f["kind"]), "required": bool(f.get("required")),
         "choices": [str(c) for c in f.get("choices") or []]}
        for f in raw
    ]  # fmt: skip
    if data.get("archived") is not None:
        row.archived_at = (row.archived_at or clock.now()) if data["archived"] else None
    row.save()
    audit.record("delivery.deliverable_type.saved", "deliverable_type", row.id, {"fields": len(row.fields)},
                 actor_id=actor.identity_id)  # fmt: skip
    return TypeView(row.id, row.name_en, row.name_ar, row.unit_id, row.fields, row.archived_at is not None)


def _specs(row: DeliverableType) -> list[FieldSpec]:
    return list(check_field_specs(row.fields))


def _clean_values(specs: Sequence[FieldSpec], values: Mapping[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
    """The brief after these changes: values are checked against the type's fields; an empty value clears one."""
    known = {s.key: s for s in specs}
    out: dict[str, Any] = dict(current)
    for key, value in values.items():
        spec = known.get(key)
        if spec is None:
            raise invalid((f"values.{key}", "unknown_field"))
        if value in (None, "", []):
            out.pop(key, None)
            continue
        if spec.kind == "number":
            try:
                value = float(value)
            except (TypeError, ValueError):
                raise invalid((f"values.{key}", "invalid_number")) from None
        elif spec.kind == "date":
            try:
                value = date.fromisoformat(str(value)).isoformat()
            except ValueError:
                raise invalid((f"values.{key}", "invalid_date")) from None
        elif spec.kind == "choice" and str(value) not in spec.choices:
            raise invalid((f"values.{key}", "invalid_choice"))
        else:
            value = str(value)[:10_000]
        out[key] = value
    return out


# deliverables ------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VersionView:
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


@dataclass(frozen=True)
class DeliverableView:
    id: uuid.UUID
    project_id: uuid.UUID
    project_name: str
    task_id: uuid.UUID | None
    deliverable_type_id: uuid.UUID
    type_name_en: str
    type_name_ar: str
    fields: list[dict[str, Any]]
    title: str
    contributor_id: uuid.UUID
    contributor_name: str
    values: dict[str, Any]
    status: str
    current_version: int
    lock: int
    versions: list[VersionView]
    can_edit: bool
    can_review: bool


def readable(actor: Actor) -> Any:
    return Deliverable.objects.filter(scope_filter(actor, PROJECTS_READ, Deliverable)) | Deliverable.objects.filter(
        contributor_id=actor.membership_id
    )


def reviewer_of(actor: Actor, deliverable: Deliverable) -> bool:
    """D-6: the project's manager, a leader above the contributor, or an organization-wide assigner; never them."""
    if deliverable.contributor_id == actor.membership_id:
        return False
    if "A" in actor.scopes(TASKS_ASSIGN):
        return True
    if Project.objects.filter(id=deliverable.project_id, manager_id=actor.membership_id).exists():
        return True
    home = org.home_units([deliverable.contributor_id]).get(deliverable.contributor_id)
    led = org.subtree_ids(org.led_units(actor.membership_id)) if actor.scopes(TASKS_ASSIGN) else frozenset()
    return bool(home and home in led)


def _view(actor: Actor, d: Deliverable) -> DeliverableView:
    versions = list(DeliverableVersion.objects.filter(deliverable=d).order_by("-number"))
    people = directory.members([d.contributor_id, *[v.submitted_by_id for v in versions],
                                *[v.reviewer_id for v in versions]])  # fmt: skip

    def name(mid: uuid.UUID | None) -> str:
        return people[mid].name if mid and mid in people else ""

    own = d.contributor_id == actor.membership_id
    manager = Project.objects.filter(id=d.project_id, manager_id=actor.membership_id).exists()
    return DeliverableView(
        d.id, d.project_id, d.project.name, d.task_id, d.deliverable_type_id, d.deliverable_type.name_en,
        d.deliverable_type.name_ar, d.deliverable_type.fields, d.title, d.contributor_id, name(d.contributor_id),
        d.values, d.status, d.current_version, d.lock,
        [VersionView(v.number, v.file_id, v.link, v.note, name(v.submitted_by_id), v.submitted_at, v.decision,
                     name(v.reviewer_id), v.review_comment, v.decided_at) for v in versions],
        (own or manager) and d.status in ("draft", "changes_requested"),
        d.status == "in_review" and reviewer_of(actor, d),
    )  # fmt: skip


def list_deliverables(actor: Actor, *, project_id: uuid.UUID | None = None, status: str = "") -> list[DeliverableView]:
    rows = readable(actor).select_related("project", "deliverable_type")
    if project_id:
        rows = rows.filter(project_id=project_id)
    if status:
        rows = rows.filter(status=status)
    return [_view(actor, d) for d in rows.distinct().order_by("-created_at")[:300]]


def get_deliverable(actor: Actor, deliverable_id: uuid.UUID) -> DeliverableView:
    d = readable(actor).select_related("project", "deliverable_type").filter(id=deliverable_id).first()
    if d is None:
        raise Problem("not_found")
    return _view(actor, d)


def create_deliverable(actor: Actor, project_id: uuid.UUID, data: Mapping[str, Any]) -> DeliverableView:
    from .projects import _readable as projects

    project = projects(actor).filter(id=project_id).first()
    if project is None:
        raise Problem("not_found")
    if project.status in ("closed", "cancelled"):
        raise Problem("state.invalid_transition", "A closed project takes no new deliverables.")
    contributor = uuid.UUID(str(data.get("contributor_id") or actor.membership_id))
    if not ProjectMember.objects.filter(project=project, membership_id=contributor).exists():
        raise invalid(("contributor_id", "not_a_project_member"))
    if contributor != actor.membership_id and project.manager_id != actor.membership_id:
        raise Problem("policy.forbidden", "The project's manager assigns deliverables to others.")
    try:
        type_id = uuid.UUID(str(data.get("deliverable_type_id")))
    except ValueError:
        raise invalid(("deliverable_type_id", "invalid_choice")) from None
    dtype = DeliverableType.objects.filter(id=type_id, archived_at__isnull=True).first()
    if dtype is None:
        raise invalid(("deliverable_type_id", "invalid_choice"))
    task = None
    if data.get("task_id"):
        task = Task.objects.filter(id=data["task_id"], project=project).first()
        if task is None:
            raise invalid(("task_id", "different_project"))
    title = str(data.get("title") or "").strip()[:300]
    if not title:
        raise invalid(("title", "required"))
    row = Deliverable(project=project, task=task, deliverable_type=dtype, title=title, contributor_id=contributor,
                      values=_clean_values(_specs(dtype), data.get("values") or {}, {}))  # fmt: skip
    row.save(force_insert=True)
    DeliverableVersion(deliverable=row, number=1).save(force_insert=True)
    audit.record("delivery.deliverable.created", "deliverable", row.id, {"project_id": str(project.id)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_deliverable(actor, row.id)


def _locked(actor: Actor, deliverable_id: uuid.UUID, lock: int | None) -> Deliverable:
    d = (readable(actor).select_for_update(of=("self",)).select_related("project", "deliverable_type")
         .filter(id=deliverable_id).first())  # fmt: skip
    if d is None:
        raise Problem("not_found")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != d.lock:
        raise Problem("conflict.version_mismatch", extra={"current_version": d.lock})
    found: Deliverable = d
    return found


def update_deliverable(actor: Actor, deliverable_id: uuid.UUID, data: Mapping[str, Any], *,
                       lock: int | None) -> DeliverableView:  # fmt: skip
    d = _locked(actor, deliverable_id, lock)
    if not _view(actor, d).can_edit:
        raise Problem("policy.forbidden")
    if "title" in data:
        d.title = str(data["title"] or d.title).strip()[:300]
    if "values" in data:
        d.values = _clean_values(_specs(d.deliverable_type), data["values"] or {}, d.values)
    d.lock += 1
    d.save()
    audit.record("delivery.deliverable.updated", "deliverable", d.id, {"fields": sorted(data)},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_deliverable(actor, d.id)


def _attachable_file(actor: Actor, file_id: uuid.UUID) -> uuid.UUID:
    f = files.readable(actor, file_id)  # 404 when not the actor's to read
    if f.context != FILE_CONTEXT or f.uploaded_by_id != actor.membership_id:
        raise invalid(("file_id", "invalid_file"))
    if f.status in ("quarantined", "rejected"):
        raise invalid(("file_id", "file_blocked"))
    return f.id


def submit_version(actor: Actor, deliverable_id: uuid.UUID, data: Mapping[str, Any], *,
                   lock: int | None) -> DeliverableView:  # fmt: skip
    """D-7: every required brief field is filled; then the version goes to internal review (D-6)."""
    d = _locked(actor, deliverable_id, lock)
    if not _view(actor, d).can_edit:
        raise Problem("policy.forbidden")
    missing = missing_fields(_specs(d.deliverable_type), d.values)
    if missing:
        raise invalid(*[(f"values.{key}", "required") for key in missing])
    file_id = _attachable_file(actor, uuid.UUID(str(data["file_id"]))) if data.get("file_id") else None
    link = str(data.get("link") or "").strip()[:1000]
    if not (file_id or link):
        raise invalid(("file_id", "file_or_link_required"))
    version = DeliverableVersion.objects.select_for_update().get(deliverable=d, number=d.current_version)
    version.file_id, version.link, version.note = file_id, link, str(data.get("note") or "")[:5000]
    version.submitted_by_id, version.submitted_at = actor.membership_id, clock.now()
    version.save()
    d.status = "in_review"
    d.lock += 1
    d.save()
    approvals.submit(
        REVIEW_REQUEST, d.id, version=d.lock, requester=actor.membership_id,
        summary=f"{d.title} (version {d.current_version})", summary_ar=f"{d.title} (الإصدار {d.current_version})",
        excluded=[d.contributor_id],
    )  # fmt: skip
    audit.record("delivery.deliverable.submitted", "deliverable", d.id, {"version": d.current_version},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("delivery.deliverable_submitted", {"deliverable_id": str(d.id), "version": d.current_version})
    return get_deliverable(actor, d.id)


def on_review_decided(actor: Actor, deliverable_id: uuid.UUID, decision: str, comment: str) -> None:
    """D-6: approval is recorded on the exact version; changes requested open the next version."""
    d = Deliverable.objects.select_for_update().get(id=deliverable_id)
    if d.status != "in_review":
        raise Problem("state.invalid_transition", "This deliverable is no longer in review.")
    version = DeliverableVersion.objects.select_for_update().get(deliverable=d, number=d.current_version)
    version.decision = "approved" if decision == "approve" else "changes_requested"
    version.reviewer_id, version.review_comment, version.decided_at = actor.membership_id, comment[:5000], clock.now()
    version.save()  # the database refuses a reviewer who submitted this version
    if decision == "approve":
        d.status = "approved"
        d.lock += 1
        d.save()
    else:
        open_next_version(d)
    audit.record(f"delivery.deliverable.{version.decision}", "deliverable", d.id,
                 {"version": version.number, "comment": comment}, actor_id=actor.identity_id)  # fmt: skip
    if decision == "approve":
        outbox.emit("delivery.deliverable_approved_internally", {"deliverable_id": str(d.id),
                                                                  "version": version.number})  # fmt: skip


def open_next_version(d: Deliverable) -> None:
    """Changes were requested, by the reviewer or the client: the work goes on in a new version."""
    d.status, d.current_version = "changes_requested", d.current_version + 1
    DeliverableVersion(deliverable=d, number=d.current_version).save(force_insert=True)
    _reopen_task(d.task_id)
    d.lock += 1
    d.save()


def _reopen_task(task_id: uuid.UUID | None) -> None:
    """D-6: the review outcome is mirrored to the task; requested changes put its work back in progress."""
    if task_id is None:
        return
    task = Task.objects.select_for_update().filter(id=task_id, status__in=("in_review", "done")).first()
    if task is None:
        return
    if task.status == "in_review":
        approvals.cancel(QUALITY_REQUEST, task.id)
    task.status, task.completed_at = "in_progress", None
    task.version += 1
    task.save()
    outbox.emit("delivery.task_status_changed", {"task_id": str(task.id), "status": task.status})


def review_approver(actor: Actor, deliverable_id: uuid.UUID) -> bool:
    d = Deliverable.objects.filter(id=deliverable_id).first()
    return d is not None and reviewer_of(actor, d)


def deliverable_lock(deliverable_id: uuid.UUID) -> int | None:
    return Deliverable.objects.filter(id=deliverable_id).values_list("lock", flat=True).first()


# the file context ----------------------------------------------------------------------------------------------


def _can_upload(actor: Actor) -> bool:
    return bool(actor.scopes(TASKS_WORK) or actor.scopes(TASKS_ASSIGN))


def _can_read(actor: Actor, file: Any) -> bool:
    if file.uploaded_by_id == actor.membership_id:
        return True
    ids = DeliverableVersion.objects.filter(file_id=file.id).values("deliverable_id")
    return bool(readable(actor).filter(id__in=ids).exists())


register(FILE_CONTEXT, ContextPolicy(can_upload=_can_upload, can_read=_can_read))
