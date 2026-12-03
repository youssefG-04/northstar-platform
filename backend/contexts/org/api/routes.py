"""Organization structure API (ADR-0029). Thin: the application layer checks authority and rules."""

import uuid
from dataclasses import asdict
from typing import Literal

from django.http import HttpRequest
from ninja import Router
from ninja.responses import Status

from contexts.iam import policy
from contexts.iam.policy import Actor
from kernel.problems import Problem

from ..application import commands, views
from .schemas import ColleagueOut, DelegationIn, LeaderIn, LeaderOut, PlaceIn, UnitIn, UnitMemberOut, UnitOut, UnitPatch

router = Router(tags=["org"])
MANAGE = "sales.structure:manage"
PEOPLE = "people.structure:manage"  # the whole organization; sales.structure covers sales units only


def _unit_out(actor: Actor, unit_id: uuid.UUID) -> UnitOut:
    found = next((u for u in views.list_units(actor) if u.id == unit_id), None)
    if found is None:
        raise Problem("not_found")
    return UnitOut.model_validate(asdict(found))


@router.get("/org/units", response=list[UnitOut])
@policy.member()
def list_units(request: HttpRequest) -> list[UnitOut]:
    return [UnitOut.model_validate(asdict(u)) for u in views.list_units(policy.current_actor(request))]


@router.get("/org/people", response=list[ColleagueOut])
@policy.member()
def list_people(request: HttpRequest) -> list[ColleagueOut]:
    """Candidates for placements, leadership and delegation (one's own department; see views.people)."""
    return [ColleagueOut.model_validate(asdict(c)) for c in views.people(policy.current_actor(request))]


@router.post("/org/units", response={201: UnitOut})
@policy.permission(MANAGE, PEOPLE)
def create_unit(request: HttpRequest, payload: UnitIn) -> Status[UnitOut]:
    actor = policy.current_actor(request)
    unit = commands.create_unit(
        actor,
        kind=payload.kind,
        name_en=payload.name_en,
        name_ar=payload.name_ar,
        parent_id=payload.parent_id,
        function=payload.function,
    )
    return Status(201, _unit_out(actor, unit.id))


@router.patch("/org/units/{unit_id}", response=UnitOut)
@policy.permission(MANAGE, PEOPLE)
def update_unit(request: HttpRequest, unit_id: uuid.UUID, payload: UnitPatch) -> UnitOut:
    actor = policy.current_actor(request)
    commands.update_unit(actor, unit_id, **payload.model_dump(exclude_unset=True))
    return _unit_out(actor, unit_id)


@router.get("/org/units/{unit_id}/members", response=list[UnitMemberOut])
@policy.member()
def list_members(request: HttpRequest, unit_id: uuid.UUID) -> list[UnitMemberOut]:
    members = views.unit_members(policy.current_actor(request), unit_id)
    return [UnitMemberOut.model_validate(asdict(m)) for m in members]


@router.post("/org/units/{unit_id}/members", response={204: None})
@policy.permission(MANAGE, PEOPLE)
def place_member(request: HttpRequest, unit_id: uuid.UUID, payload: PlaceIn) -> Status[None]:
    commands.place_member(policy.current_actor(request), unit_id, payload.membership_id, payload.records)
    return Status(204, None)


@router.delete("/org/units/{unit_id}/members/{membership_id}", response={204: None})
@policy.permission(MANAGE, PEOPLE)
def remove_member(
    request: HttpRequest, unit_id: uuid.UUID, membership_id: uuid.UUID, records: Literal["follow", "keep"] = "follow"
) -> Status[None]:
    commands.remove_member(policy.current_actor(request), unit_id, membership_id, records)
    return Status(204, None)


@router.post("/org/units/{unit_id}/leaders", response={201: LeaderOut})
@policy.permission(MANAGE, PEOPLE)
def appoint_leader(request: HttpRequest, unit_id: uuid.UUID, payload: LeaderIn) -> Status[LeaderOut]:
    actor = policy.current_actor(request)
    leadership = commands.appoint_leader(actor, unit_id, payload.membership_id)
    return Status(201, LeaderOut.model_validate(asdict(views.leader_view(leadership))))


@router.post("/org/units/{unit_id}/delegations", response={201: LeaderOut})
@policy.member()  # a lead delegates their own leadership; authority is checked by the command
def delegate(request: HttpRequest, unit_id: uuid.UUID, payload: DelegationIn) -> Status[LeaderOut]:
    actor = policy.current_actor(request)
    leadership = commands.delegate(actor, unit_id, payload.membership_id, payload.ends_at)
    return Status(201, LeaderOut.model_validate(asdict(views.leader_view(leadership))))


@router.delete("/org/leaderships/{leadership_id}", response={204: None})
@policy.member()  # the leader, the delegator or a structure manager above; others get 404
def end_leadership(request: HttpRequest, leadership_id: uuid.UUID) -> Status[None]:
    commands.end_leadership(policy.current_actor(request), leadership_id)
    return Status(204, None)
