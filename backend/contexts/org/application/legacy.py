"""The organization tree from the legacy platform (FR-MIG-01; ADR-0051): departments, their teams, who works where
and who leads what, loaded as they were into a new organization. The importer (contexts.migration) calls it inside
the organization's tenant context and audits what it loads.
"""

import uuid
from dataclasses import dataclass

from ..domain.tree import depth_of, path_for
from ..infrastructure.models import OrgUnit, UnitLeadership, UnitMembership


@dataclass(frozen=True)
class Unit:
    id: uuid.UUID
    name_en: str
    name_ar: str
    parent_id: uuid.UUID | None  # a team's department; None for a department
    function: str = ""  # "sales" for a Sales Department


@dataclass(frozen=True)
class Loaded:
    units: int
    placements: int
    leaders: int


def load(
    units: list[Unit],
    placements: list[tuple[uuid.UUID, uuid.UUID]],
    leaders: list[tuple[uuid.UUID, uuid.UUID]],
    by: uuid.UUID,
) -> Loaded:
    """`placements` and `leaders` are (unit, membership) pairs; `by` is the membership the records name as author."""
    paths: dict[uuid.UUID, str] = {}
    for unit in sorted(units, key=lambda u: u.parent_id is not None):  # departments before their teams
        parent_path = paths[unit.parent_id] if unit.parent_id else None
        path = path_for(parent_path, unit.id)
        OrgUnit(
            id=unit.id, kind="team" if unit.parent_id else "department", function=unit.function,
            name_en=unit.name_en.strip(), name_ar=unit.name_ar.strip(), parent_id=unit.parent_id, path=path,
            depth=depth_of(path),
        ).save(force_insert=True)  # fmt: skip
        paths[unit.id] = path
    home = {m: u for u, m in placements}  # one current placement per person: the last one given wins
    UnitMembership.objects.bulk_create(
        [UnitMembership(unit_id=u, membership_id=m, placed_by_id=by) for m, u in home.items()]
    )
    led = list(dict.fromkeys(leaders))
    UnitLeadership.objects.bulk_create([UnitLeadership(unit_id=u, membership_id=m, granted_by_id=by) for u, m in led])
    return Loaded(len(units), len(home), len(led))
