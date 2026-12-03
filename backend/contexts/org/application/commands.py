"""Changes to the organization structure (ADR-0029). Every command: authority check, rule check, effective-dated
write, audit record. One command is one transaction (the request's)."""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Literal

from django.db.models import F, Value
from django.db.models.functions import Concat, Substr

from contexts.iam import directory
from contexts.iam.policy import Actor
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.tree import (
    MAX_DEPTH,
    TreeError,
    check_delegation,
    check_function,
    check_move,
    check_parent,
    depth_of,
    path_for,
)
from ..infrastructure.models import OrgUnit, UnitLeadership, UnitMembership
from .queries import _current, led_units, structure_authority

Records = Literal["follow", "keep"]
MemberMovedHook = Callable[[uuid.UUID, uuid.UUID | None, uuid.UUID | None], None]
_MEMBER_MOVED: list[MemberMovedHook] = []


def on_member_moved(hook: MemberMovedHook) -> None:
    """Modules that stamp records with the owner's unit (CRM) register here; hooks run in the same transaction,
    so records never point at a unit their owner left (when the move says the records follow)."""
    _MEMBER_MOVED.append(hook)


def _invalid(field: str, code: str) -> Problem:
    return Problem("validation.invalid", errors=[{"field": field, "code": code}])


def _unit(unit_id: uuid.UUID, *, lock: bool = False) -> OrgUnit:
    queryset = OrgUnit.objects.select_for_update() if lock else OrgUnit.objects
    unit = queryset.filter(id=unit_id).first()
    if unit is None:
        raise Problem("not_found")
    return unit


def _authority(actor: Actor, unit: OrgUnit, *, strictly_below: bool) -> None:
    """The actor manages everything (A), or the unit is in the subtree of a unit they lead. For changes to a unit
    itself (move, leaders, archive) it must be strictly below: nobody reshapes or appoints their own unit."""
    authority = structure_authority(actor)
    if authority.everything or (authority.all_sales and unit.id in authority.sales_units):
        return
    if unit.id not in authority.covered:
        raise Problem("not_found")  # outside the actor's structure: not disclosed
    if strictly_below and unit.id in {u.id for u in led_units(actor.membership_id)}:
        raise Problem("policy.forbidden", "You cannot change or appoint the leadership of a unit you lead.")


def _staff(membership_id: uuid.UUID, field: str = "membership_id") -> None:
    if membership_id not in directory.active_staff([membership_id]):
        raise _invalid(field, "invalid_member")


def create_unit(
    actor: Actor, *, kind: str, name_en: str, name_ar: str, parent_id: uuid.UUID | None, function: str = ""
) -> OrgUnit:
    if not (name_en.strip() or name_ar.strip()):
        raise _invalid("name_en", "name_required")
    parent = _unit(parent_id) if parent_id else None
    if parent is None:
        if not structure_authority(actor).may_create_department(function):
            raise _invalid("parent_id", "required")  # only organization-wide managers create departments
    else:
        _authority(actor, parent, strictly_below=False)
    try:
        check_parent(kind, parent.kind if parent else None, parent.depth if parent else 0)
        check_function(kind, function)
    except TreeError as exc:
        raise _invalid("function" if str(exc).startswith("function") else "kind", str(exc)) from None
    unit = OrgUnit(kind=kind, function=function, name_en=name_en.strip(), name_ar=name_ar.strip(), parent=parent)
    unit.path = path_for(parent.path if parent else None, unit.id)
    unit.depth = depth_of(unit.path)
    unit.save(force_insert=True)
    audit.record(
        "org.unit.created",
        "org_unit",
        unit.id,
        {"kind": kind, "function": function, "name_en": unit.name_en, "name_ar": unit.name_ar,
         "parent_id": str(parent_id) if parent_id else None},
        actor_id=actor.identity_id,
    )  # fmt: skip
    return unit


def update_unit(
    actor: Actor,
    unit_id: uuid.UUID,
    *,
    name_en: str | None = None,
    name_ar: str | None = None,
    parent_id: uuid.UUID | None = None,
    archived: bool | None = None,
) -> OrgUnit:
    unit = _unit(unit_id, lock=True)
    changes: dict[str, object] = {}
    if name_en is not None or name_ar is not None:
        _authority(actor, unit, strictly_below=False)
        new_en = unit.name_en if name_en is None else name_en.strip()
        new_ar = unit.name_ar if name_ar is None else name_ar.strip()
        if not (new_en or new_ar):
            raise _invalid("name_en", "name_required")
        changes |= {"name_en": [unit.name_en, new_en], "name_ar": [unit.name_ar, new_ar]}
        unit.name_en, unit.name_ar = new_en, new_ar
    if parent_id is not None and parent_id != unit.parent_id:
        _move(actor, unit, parent_id)
        changes["parent_id"] = str(parent_id)
    if archived is not None and archived != (unit.archived_at is not None):
        _authority(actor, unit, strictly_below=True)
        if archived:
            busy = (
                UnitMembership.objects.filter(unit=unit, ends_at__isnull=True).exists()
                or UnitLeadership.objects.filter(_current(), unit=unit).exists()
                or OrgUnit.objects.filter(parent=unit, archived_at__isnull=True).exists()
            )
            if busy:
                raise Problem("conflict.in_use", "Move its people, leaders and sub-units first.")
        unit.archived_at = clock.now() if archived else None
        changes["archived"] = archived
    unit.save()
    if changes:
        audit.record("org.unit.updated", "org_unit", unit.id, changes, actor_id=actor.identity_id)
    return unit


def _move(actor: Actor, unit: OrgUnit, parent_id: uuid.UUID) -> None:
    """Move a unit and its whole subtree (for example a team to another Sales Manager's group)."""
    _authority(actor, unit, strictly_below=True)
    parent = _unit(parent_id, lock=True)
    _authority(actor, parent, strictly_below=False)
    try:
        check_move(unit.path, parent.path)
        check_parent(unit.kind, parent.kind, parent.depth)
    except TreeError as exc:
        raise _invalid("parent_id", str(exc)) from None
    old_path, new_path = unit.path, path_for(parent.path, unit.id)
    deepest = max(depth_of(p) for p in OrgUnit.objects.filter(path__startswith=old_path).values_list("path", flat=True))
    if parent.depth + 1 + (deepest - unit.depth) > MAX_DEPTH:
        raise _invalid("parent_id", "too_deep")
    OrgUnit.objects.filter(path__startswith=old_path).update(
        path=Concat(Value(new_path), Substr("path", len(old_path) + 1)),
        depth=F("depth") + (parent.depth + 1 - unit.depth),
    )
    unit.refresh_from_db()
    unit.parent = parent
    outbox.emit("org.unit_moved", {"unit_id": str(unit.id), "parent_id": str(parent.id)})


def place_member(actor: Actor, unit_id: uuid.UUID, membership_id: uuid.UUID, records: Records) -> UnitMembership:
    """Set a person's home unit. Their records follow them (the default) or stay with the previous unit."""
    unit = _unit(unit_id)
    if unit.archived_at is not None:
        raise _invalid("unit_id", "archived")
    _authority(actor, unit, strictly_below=False)
    _staff(membership_id)
    current = UnitMembership.objects.select_for_update().filter(membership_id=membership_id, ends_at__isnull=True)
    previous = current.first()
    if previous is not None:
        if previous.unit_id == unit.id:
            return previous
        _authority(actor, _unit(previous.unit_id), strictly_below=False)  # both ends must be the actor's
        previous.ends_at = clock.now()
        previous.save(update_fields=["ends_at"])
    placement = UnitMembership(unit=unit, membership_id=membership_id, placed_by_id=actor.membership_id)
    placement.save(force_insert=True)
    old_unit = previous.unit_id if previous else None
    if records == "follow":
        for hook in _MEMBER_MOVED:
            hook(membership_id, old_unit, unit.id)
    audit.record(
        "org.member.placed",
        "membership",
        membership_id,
        {"from": str(old_unit) if old_unit else None, "to": str(unit.id), "records": records},
        actor_id=actor.identity_id,
    )
    return placement


def remove_member(actor: Actor, unit_id: uuid.UUID, membership_id: uuid.UUID, records: Records) -> None:
    """End a person's placement. Records that follow become unassigned (visible to the Sales Director)."""
    unit = _unit(unit_id)
    _authority(actor, unit, strictly_below=False)
    placement = (
        UnitMembership.objects.select_for_update()
        .filter(unit=unit, membership_id=membership_id, ends_at__isnull=True)
        .first()
    )
    if placement is None:
        raise Problem("not_found")
    placement.ends_at = clock.now()
    placement.save(update_fields=["ends_at"])
    if records == "follow":
        for hook in _MEMBER_MOVED:
            hook(membership_id, unit.id, None)
    audit.record(
        "org.member.removed", "membership", membership_id, {"from": str(unit.id), "records": records},
        actor_id=actor.identity_id,
    )  # fmt: skip


def appoint_leader(actor: Actor, unit_id: uuid.UUID, membership_id: uuid.UUID) -> UnitLeadership:
    unit = _unit(unit_id)
    _authority(actor, unit, strictly_below=True)
    _staff(membership_id)
    existing = UnitLeadership.objects.filter(_current(), unit=unit, membership_id=membership_id, kind="lead").first()
    if existing:
        return existing
    leadership = UnitLeadership(unit=unit, membership_id=membership_id, kind="lead", granted_by_id=actor.membership_id)
    leadership.save(force_insert=True)
    audit.record(
        "org.leader.appointed", "org_unit", unit.id, {"membership_id": str(membership_id)}, actor_id=actor.identity_id
    )
    outbox.emit("org.leader_appointed", {"unit_id": str(unit.id), "membership_id": str(membership_id)})
    return leadership


def delegate(actor: Actor, unit_id: uuid.UUID, membership_id: uuid.UUID, ends_at: datetime) -> UnitLeadership:
    """A current lead hands their leadership of one unit to someone else for at most 30 days. Delegates cannot
    delegate further; a structure manager above the unit may also arrange a delegation."""
    unit = _unit(unit_id)
    source = UnitLeadership.objects.filter(
        _current(), unit=unit, membership_id=actor.membership_id, kind="lead"
    ).first()
    if source is None:
        if UnitLeadership.objects.filter(_current(), unit=unit, membership_id=actor.membership_id).exists():
            raise Problem("policy.forbidden", "A delegate cannot delegate the leadership further.")
        _authority(actor, unit, strictly_below=True)
    if membership_id == actor.membership_id:
        raise _invalid("membership_id", "self")
    _staff(membership_id)
    now = clock.now()
    try:
        check_delegation(now, ends_at)
    except TreeError as exc:
        raise _invalid("ends_at", str(exc)) from None
    delegation = UnitLeadership(
        unit=unit,
        membership_id=membership_id,
        kind="delegate",
        starts_at=now,
        ends_at=ends_at,
        delegated_from=source,
        granted_by_id=actor.membership_id,
    )
    delegation.save(force_insert=True)
    audit.record(
        "org.leader.delegated",
        "org_unit",
        unit.id,
        {"membership_id": str(membership_id), "ends_at": ends_at.isoformat()},
        actor_id=actor.identity_id,
    )
    return delegation


def end_leadership(actor: Actor, leadership_id: uuid.UUID) -> None:
    """End a lead or a delegation now. Allowed for a structure manager above the unit, for the person who granted a
    delegation, and for the leader themself (stepping down). Ending a lead ends the delegations made from it."""
    leadership = UnitLeadership.objects.select_for_update().filter(_current(), id=leadership_id).first()
    if leadership is None:
        raise Problem("not_found")
    own = leadership.membership_id == actor.membership_id
    granted = leadership.kind == "delegate" and leadership.granted_by_id == actor.membership_id
    if not (own or granted):
        authority = structure_authority(actor)
        led = {u.id for u in led_units(actor.membership_id)}
        organization_wide = authority.everything or (
            authority.all_sales and leadership.unit_id in authority.sales_units
        )
        if not organization_wide and (leadership.unit_id not in authority.covered or leadership.unit_id in led):
            raise Problem("not_found")
    now = clock.now()
    ended = UnitLeadership.objects.filter(_current(now)).filter(id=leadership.id)
    ended.update(ends_at=now)
    UnitLeadership.objects.filter(_current(now), delegated_from=leadership).update(ends_at=now)
    audit.record(
        "org.leader.ended", "org_unit", leadership.unit_id,
        {"leadership_id": str(leadership.id), "membership_id": str(leadership.membership_id), "kind": leadership.kind},
        actor_id=actor.identity_id,
    )  # fmt: skip
