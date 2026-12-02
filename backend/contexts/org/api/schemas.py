"""Organization structure API schemas."""

import uuid
from datetime import datetime
from typing import Literal

from ninja import Schema

Kind = Literal["department", "group", "team"]


class PersonOut(Schema):
    id: uuid.UUID
    name: str
    email: str


class LeaderOut(Schema):
    id: uuid.UUID
    member: PersonOut
    kind: Literal["lead", "delegate"]
    starts_at: datetime
    ends_at: datetime | None


class UnitOut(Schema):
    id: uuid.UUID
    kind: Kind
    function: Literal["", "sales"]
    name_en: str
    name_ar: str
    parent_id: uuid.UUID | None
    depth: int
    archived: bool
    leaders: list[LeaderOut]
    members_count: int
    can_manage: bool
    full: bool


class UnitIn(Schema):
    kind: str
    name_en: str = ""
    name_ar: str = ""
    parent_id: uuid.UUID | None = None
    function: str = ""


class UnitPatch(Schema):
    name_en: str | None = None
    name_ar: str | None = None
    parent_id: uuid.UUID | None = None
    archived: bool | None = None


class UnitMemberOut(Schema):
    member: PersonOut
    since: datetime


class PlaceIn(Schema):
    membership_id: uuid.UUID
    records: Literal["follow", "keep"] = "follow"


class LeaderIn(Schema):
    membership_id: uuid.UUID


class DelegationIn(Schema):
    membership_id: uuid.UUID
    ends_at: datetime


class ColleagueOut(Schema):
    member: PersonOut
    unit_id: uuid.UUID | None
