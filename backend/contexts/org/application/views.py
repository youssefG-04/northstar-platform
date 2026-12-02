"""Read models of the structure for screens. What a person sees:
- organization-wide structure readers (scope A): every unit;
- leaders: the units they lead and everything below, plus the ancestors of those units (names only, to draw
  the tree) and their own home unit.
Members lists are shown only for units the person may manage or read in full."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from django.db.models import Count, Q

from contexts.iam import directory
from contexts.iam.policy import Actor
from kernel import clock
from kernel.problems import Problem

from ..infrastructure.models import OrgUnit, UnitLeadership, UnitMembership
from .queries import _current, home_units, led_units, subtree_ids


@dataclass(frozen=True)
class Person:
    id: uuid.UUID
    name: str
    email: str


@dataclass(frozen=True)
class LeaderView:
    id: uuid.UUID
    member: Person
    kind: str
    starts_at: datetime
    ends_at: datetime | None


@dataclass(frozen=True)
class UnitView:
    id: uuid.UUID
    kind: str
    function: str
    name_en: str
    name_ar: str
    parent_id: uuid.UUID | None
    depth: int
    archived: bool
    leaders: list[LeaderView]
    members_count: int
    can_manage: bool
    full: bool  # members and leaders visible (else only the name, as an ancestor or one's own unit)


def _reach(actor: Actor) -> tuple[bool, frozenset[uuid.UUID]]:
    everything = "A" in actor.scopes("sales.structure:read")
    return everything, frozenset() if everything else subtree_ids(led_units(actor.membership_id))


def _people(ids: list[uuid.UUID]) -> dict[uuid.UUID, Person]:
    return {k: Person(v.id, v.name, v.email) for k, v in directory.members(ids).items()}


def leader_view(leadership: UnitLeadership) -> LeaderView:
    person = _people([leadership.membership_id])[leadership.membership_id]
    return LeaderView(leadership.id, person, leadership.kind, leadership.starts_at, leadership.ends_at)


def list_units(actor: Actor) -> list[UnitView]:
    everything, covered = _reach(actor)
    manage_all = "A" in actor.scopes("sales.structure:manage")
    can_manage_scoped = bool(actor.scopes("sales.structure:manage"))
    queryset = OrgUnit.objects.all()
    if not everything:
        visible = set(covered)
        home = home_units([actor.membership_id]).get(actor.membership_id)
        if home:
            visible.add(home)
        paths = OrgUnit.objects.filter(id__in=visible).values_list("path", flat=True)
        ancestors = {uuid.UUID(part) for p in paths for part in p.strip("/").split("/")}
        queryset = queryset.filter(id__in=visible | ancestors)
    units = list(
        queryset.annotate(
            members_count=Count("placements", filter=Q(placements__ends_at__isnull=True), distinct=True)
        ).order_by("path")
    )
    full_ids = {u.id for u in units} if everything else set(covered)
    leaderships = list(UnitLeadership.objects.filter(_current(), unit_id__in=full_ids).order_by("kind", "starts_at"))
    people = _people([lead.membership_id for lead in leaderships])
    by_unit: dict[uuid.UUID, list[LeaderView]] = {}
    for lead in leaderships:
        if lead.membership_id in people:
            by_unit.setdefault(lead.unit_id, []).append(
                LeaderView(lead.id, people[lead.membership_id], lead.kind, lead.starts_at, lead.ends_at)
            )
    return [
        UnitView(
            id=u.id,
            kind=u.kind,
            function=u.function,
            name_en=u.name_en,
            name_ar=u.name_ar,
            parent_id=u.parent_id,
            depth=u.depth,
            archived=u.archived_at is not None,
            leaders=by_unit.get(u.id, []),
            members_count=getattr(u, "members_count", 0) if u.id in full_ids else 0,
            can_manage=manage_all or (can_manage_scoped and u.id in covered),
            full=u.id in full_ids,
        )
        for u in units
    ]


@dataclass(frozen=True)
class MemberView:
    member: Person
    since: datetime


def unit_members(actor: Actor, unit_id: uuid.UUID) -> list[MemberView]:
    everything, covered = _reach(actor)
    if not everything and unit_id not in covered:
        raise Problem("not_found")
    if not OrgUnit.objects.filter(id=unit_id).exists():
        raise Problem("not_found")
    placements = list(
        UnitMembership.objects.filter(unit_id=unit_id, ends_at__isnull=True, starts_at__lte=clock.now()).order_by(
            "starts_at"
        )
    )
    people = _people([p.membership_id for p in placements])
    return [MemberView(people[p.membership_id], p.starts_at) for p in placements if p.membership_id in people]


@dataclass(frozen=True)
class Colleague:
    member: Person
    unit_id: uuid.UUID | None


def people(actor: Actor) -> list[Colleague]:
    """Candidates for placements, leadership and delegation, as a directory of one's own department:
    - organization-wide structure managers: every active staff member;
    - others: staff placed in the same department (root unit) as the units they lead or belong to, plus staff not
      placed anywhere when they may change the structure (to place new hires)."""
    placements = dict(UnitMembership.objects.filter(ends_at__isnull=True).values_list("membership_id", "unit_id"))
    if "A" in actor.scopes("sales.structure:manage") or "A" in actor.scopes("sales.structure:read"):
        ids = directory.all_active_staff()
    else:
        mine = [u.path for u in led_units(actor.membership_id)]
        home = home_units([actor.membership_id]).get(actor.membership_id)
        if home:
            mine += list(OrgUnit.objects.filter(id=home).values_list("path", flat=True))
        roots = {p.strip("/").split("/")[0] for p in mine}
        query = Q(pk__in=[])
        for root in roots:
            query |= Q(path__startswith=f"/{root}/")
        units = set(OrgUnit.objects.filter(query).values_list("id", flat=True))
        ids = {m for m, u in placements.items() if u in units}
        if actor.scopes("sales.structure:manage"):
            ids |= directory.all_active_staff() - set(placements)
        ids &= directory.active_staff(ids)
    found = _people(list(ids))
    return sorted((Colleague(p, placements.get(i)) for i, p in found.items()), key=lambda c: c.member.email)
