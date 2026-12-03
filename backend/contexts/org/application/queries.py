"""Queries other modules use to resolve hierarchical scopes (ADR-0029). All run under row-level security."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from django.db.models import Q

from contexts.iam.policy import Actor
from kernel import clock

from ..infrastructure.models import OrgUnit, UnitLeadership, UnitMembership


def _current(at: datetime | None = None) -> Q:
    now = at or clock.now()
    return Q(starts_at__lte=now) & (Q(ends_at__isnull=True) | Q(ends_at__gt=now))


@dataclass(frozen=True)
class Coverage:
    """What a hierarchical scope reaches for one actor: the units below the units they lead or deputize, and (D
    only) unassigned sales records."""

    unit_ids: frozenset[uuid.UUID]
    unassigned: bool
    sales_unit_ids: frozenset[uuid.UUID]


def led_units(membership_id: uuid.UUID) -> list[OrgUnit]:
    """Units the member leads or is a delegate for right now."""
    unit_ids = UnitLeadership.objects.filter(_current(), membership_id=membership_id).values("unit_id")
    return list(OrgUnit.objects.filter(id__in=unit_ids).only("id", "path", "kind", "function"))


def subtree_ids(roots: Iterable[OrgUnit]) -> frozenset[uuid.UUID]:
    query = Q(pk__in=[])
    for root in roots:
        query |= Q(path__startswith=root.path)
    return frozenset(OrgUnit.objects.filter(query).values_list("id", flat=True))


def sales_unit_ids() -> frozenset[uuid.UUID]:
    return subtree_ids(OrgUnit.objects.filter(kind="department", function="sales").only("path"))


def coverage(actor: Actor, scope: str) -> Coverage:
    """Memoized per request on the actor (scopes are evaluated several times per request)."""
    key = f"org.coverage.{scope}"
    if key not in actor.extras:
        led = led_units(actor.membership_id)
        actor.extras[key] = Coverage(
            unit_ids=subtree_ids(led),
            unassigned=scope == "D" and any(u.kind == "department" and u.function == "sales" for u in led),
            sales_unit_ids=sales_unit_ids() if scope == "D" else frozenset(),
        )
    cov: Coverage = actor.extras[key]
    return cov


def home_units(membership_ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, uuid.UUID]:
    wanted = {m for m in membership_ids if m is not None}
    if not wanted:
        return {}
    rows = UnitMembership.objects.filter(membership_id__in=wanted, ends_at__isnull=True).values_list(
        "membership_id", "unit_id"
    )
    return dict(rows)


def members_of(unit_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """People whose current home unit is one of these units."""
    return set(
        UnitMembership.objects.filter(unit_id__in=set(unit_ids), ends_at__isnull=True).values_list(
            "membership_id", flat=True
        )
    )


@dataclass(frozen=True)
class UnitRef:
    id: uuid.UUID
    name_en: str
    name_ar: str


def unit_refs(ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, UnitRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = OrgUnit.objects.filter(id__in=wanted).values_list("id", "name_en", "name_ar")
    return {i: UnitRef(i, en, ar) for i, en, ar in rows}


SALES_STRUCTURE = "sales.structure:manage"
PEOPLE_STRUCTURE = "people.structure:manage"


@dataclass(frozen=True)
class StructureAuthority:
    """Which units an actor may reshape (S1.1). `people.structure` covers the whole organization; `sales.structure`
    covers sales units only. Organization-wide grants (A) cover every unit of their kind; narrower grants cover the
    subtrees of the units the actor currently leads."""

    everything: bool  # people.structure at A: every unit
    all_sales: bool  # sales.structure at A: every sales unit
    covered: frozenset[uuid.UUID]  # below the actor's leadership, within the capabilities they hold
    sales_units: frozenset[uuid.UUID]

    def manages(self, unit_id: uuid.UUID) -> bool:
        return self.everything or (self.all_sales and unit_id in self.sales_units) or unit_id in self.covered

    def may_create_department(self, function: str) -> bool:
        return self.everything or (self.all_sales and function == "sales")


def structure_authority(actor: Actor) -> StructureAuthority:
    people, sales = actor.scopes(PEOPLE_STRUCTURE), actor.scopes(SALES_STRUCTURE)
    sales_units = sales_unit_ids()
    led = subtree_ids(led_units(actor.membership_id)) if (people or sales) else frozenset()
    covered = frozenset(u for u in led if people or u in sales_units)
    return StructureAuthority("A" in people, "A" in sales, covered, sales_units)


def subtree_of(unit_id: uuid.UUID) -> frozenset[uuid.UUID]:
    """A unit and every unit below it (empty when the unit does not exist)."""
    return subtree_ids(OrgUnit.objects.filter(id=unit_id).only("path"))


def leaders_of(unit_id: uuid.UUID) -> list[uuid.UUID]:
    """The unit's current leaders and delegates (approval chains: team lead, department head)."""
    return list(
        UnitLeadership.objects.filter(_current(), unit_id=unit_id)
        .order_by("kind", "starts_at")
        .values_list("membership_id", flat=True)
    )


def ancestry(unit_id: uuid.UUID) -> list[uuid.UUID]:
    """The unit and its ancestors, from the root department down to the unit (empty if unknown)."""
    path = OrgUnit.objects.filter(id=unit_id).values_list("path", flat=True).first()
    return [uuid.UUID(part) for part in path.strip("/").split("/")] if path else []
