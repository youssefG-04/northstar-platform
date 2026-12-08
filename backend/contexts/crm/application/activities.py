"""Activities (FR-CRM-04): calls, meetings, e-mails and tasks. An activity is linked to at least one CRM record the
actor may read, and carries its own owner and owning unit for scoping (like every sales record)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db import models

from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from kernel import audit, clock
from kernel.pagination import InvalidCursor, keyset_page
from kernel.problems import Problem

from ..domain.activities import LINKS, check_links, clean_activity
from ..domain.records import FieldError
from ..infrastructure.models import Activity, Company, Contact, Lead, Opportunity
from ..policies import PIPELINE_MANAGE, PIPELINE_READ, READ
from .common import Member, check_version, invalid, members, plain
from .companies import UNSET, check_assignment, default_assignment, stamp

# Link -> (model, permission needed to read it).
LINK_MODELS: dict[str, tuple[type[models.Model], str]] = {
    "company_id": (Company, READ),
    "contact_id": (Contact, READ),
    "lead_id": (Lead, PIPELINE_READ),
    "opportunity_id": (Opportunity, PIPELINE_READ),
}


@dataclass(frozen=True)
class ActivityView:
    id: uuid.UUID
    kind: str
    subject: str
    due_at: datetime | None
    status: str
    done_at: datetime | None
    outcome: str
    notes: str
    company_id: uuid.UUID | None
    contact_id: uuid.UUID | None
    lead_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    owner: Member | None
    version: int
    created_at: datetime
    can_edit: bool


def _views(rows: list[Activity]) -> list[ActivityView]:
    people = members(a.owner_id for a in rows)
    return [
        ActivityView(
            a.id, a.kind, a.subject, a.due_at, a.status, a.done_at, a.outcome, a.notes, a.company_id, a.contact_id,
            a.lead_id, a.opportunity_id, people.get(a.owner_id), a.version, a.created_at,
            bool(getattr(a, "can_edit", False)),
        )
        for a in rows
    ]  # fmt: skip


def _annotated(actor: Actor) -> Any:
    return Activity.objects.filter(scope_filter(actor, PIPELINE_READ, Activity)).annotate(
        can_edit=can_annotation(actor, PIPELINE_MANAGE, Activity)
    )


def list_activities(
    actor: Actor, *, links: Mapping[str, uuid.UUID | None], status: str = "", mine: bool = False,
    cursor: str | None = None, limit: int = 50,
) -> tuple[list[ActivityView], str | None]:  # fmt: skip
    queryset = _annotated(actor)
    for column, value in links.items():
        if value is not None:
            queryset = queryset.filter(**{column: value})
    if status:
        queryset = queryset.filter(status=status)
    if mine:
        queryset = queryset.filter(owner_id=actor.membership_id)
    try:
        page = keyset_page(queryset, cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return _views(page.items), page.next_cursor


def get_activity(actor: Actor, activity_id: uuid.UUID) -> ActivityView:
    row = _annotated(actor).filter(id=activity_id).first()
    if row is None:
        raise Problem("not_found")
    return _views([row])[0]


def _check_links(actor: Actor, links: Mapping[str, uuid.UUID | None]) -> dict[str, uuid.UUID | None]:
    """Every linked record must exist and be readable by the actor; out-of-scope links answer 404."""
    if errors := check_links(links):
        raise invalid(errors)
    resolved: dict[str, uuid.UUID | None] = {}
    for column in LINKS:
        value = links.get(column)
        if value is None:
            resolved[column] = None
            continue
        model, permission = LINK_MODELS[column]
        if not model._default_manager.filter(scope_filter(actor, permission, model), pk=value).exists():
            raise Problem("not_found")
        resolved[column] = value
    return resolved


def create_activity(
    actor: Actor, fields: Mapping[str, object], *, links: Mapping[str, uuid.UUID | None],
    owner_id: uuid.UUID | None = None,
) -> ActivityView:  # fmt: skip
    data, errors = clean_activity(fields)
    if errors or data is None:
        raise invalid(errors)
    resolved = _check_links(actor, links)
    default_owner, _ = default_assignment(actor)
    owner = owner_id or default_owner
    check_assignment(actor, owner != default_owner, owner, False)
    now = clock.now()
    activity = Activity(
        kind=data.kind, subject=data.subject, due_at=data.due_at, notes=data.notes, owner_id=owner,
        created_by_id=actor.membership_id, created_at=now, updated_at=now, **resolved,
    )  # fmt: skip
    stamp(activity)
    activity.save(force_insert=True)
    if not can(actor, PIPELINE_MANAGE, activity):
        raise Problem("policy.forbidden", "The owner is outside your teams.")
    audit.record(
        "crm.activity.created", "activity", activity.id,
        plain({"kind": data.kind, "subject": data.subject, **resolved}), actor_id=actor.identity_id,
    )  # fmt: skip
    return get_activity(actor, activity.id)


def _locked(actor: Actor, activity_id: uuid.UUID) -> Activity:
    row = (
        Activity.objects.select_for_update(of=("self",))
        .filter(scope_filter(actor, PIPELINE_READ, Activity), id=activity_id)
        .first()
    )
    if row is None:
        raise Problem("not_found")
    if not can(actor, PIPELINE_MANAGE, row):
        raise Problem("policy.forbidden")
    return row


def update_activity(
    actor: Actor, activity_id: uuid.UUID, changes: Mapping[str, object], *, expected_version: int | None,
    owner_id: uuid.UUID | None = UNSET,
) -> ActivityView:  # fmt: skip
    row = _locked(actor, activity_id)
    check_version(row.version, expected_version)
    if row.status != "open":
        raise Problem("state.invalid_transition", "A finished activity is a historical record.")
    current = {"kind": row.kind, "subject": row.subject, "due_at": row.due_at, "notes": row.notes}
    data, errors = clean_activity(current | dict(changes))
    if errors or data is None:
        raise invalid(errors)
    row.kind, row.subject, row.due_at, row.notes = data.kind, data.subject, data.due_at, data.notes
    new_owner = row.owner_id if owner_id is UNSET or owner_id is None else owner_id
    check_assignment(actor, new_owner != row.owner_id, new_owner, False)
    if new_owner != row.owner_id:
        row.owner_id = new_owner
        stamp(row)
    row.version += 1
    row.updated_at = clock.now()
    row.save()
    if not can(actor, PIPELINE_MANAGE, row):
        raise Problem("policy.forbidden", "The owner is outside your teams.")
    audit.record("crm.activity.updated", "activity", row.id, plain(dict(changes)), actor_id=actor.identity_id)
    return get_activity(actor, row.id)


def finish_activity(
    actor: Actor, activity_id: uuid.UUID, *, status: str, outcome: str, expected_version: int | None
) -> ActivityView:
    """Complete (with an outcome) or cancel an open activity."""
    if status not in ("done", "cancelled"):
        raise invalid([FieldError("status", "invalid_choice")])
    row = _locked(actor, activity_id)
    check_version(row.version, expected_version)
    if row.status != "open":
        raise Problem("state.invalid_transition", "This activity is already finished.")
    if len(outcome) > 5000:
        raise invalid([FieldError("outcome", "too_long")])
    now = clock.now()
    row.status, row.outcome = status, outcome.strip()
    row.done_at = now if status == "done" else None
    row.version += 1
    row.updated_at = now
    row.save()
    audit.record("crm.activity.finished", "activity", row.id, {"status": status}, actor_id=actor.identity_id)
    return get_activity(actor, row.id)


def overdue(actor: Actor, now: datetime) -> int:
    """One's own activities past their due time and not done yet."""
    return Activity.objects.filter(owner_id=actor.membership_id, done_at__isnull=True, due_at__lt=now).count()
