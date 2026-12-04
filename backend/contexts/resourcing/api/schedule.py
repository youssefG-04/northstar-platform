"""Resource schedule API (S1.6b): capacity by person and week, and bookings. Thin: the application layer holds the
rules (N-11, N-12)."""

import uuid
from dataclasses import asdict
from datetime import date
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Field, Router, Schema
from ninja.params import P, QueryEx
from ninja.responses import Status

from contexts.iam import policy

from ..application import bookings
from ..policies import SCHEDULE_MANAGE, SCHEDULE_READ
from .routes import IfMatch, _lock

router = Router(tags=["schedule"])
Confidence = Literal["confirmed", "tentative"]


class ScheduleRoleOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str


class ScheduleUnitOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str


class ScheduleWeekOut(Schema):
    start: date
    end: date


class CapacityCellOut(Schema):
    week_start: date
    capacity_minutes: int
    leave_minutes: int
    holidays: int
    confirmed_minutes: int
    tentative_minutes: int
    utilization: int | None
    over: bool


class CapacityPersonOut(Schema):
    membership_id: uuid.UUID
    name: str
    unit: ScheduleUnitOut | None
    cells: list[CapacityCellOut]


class RoleDemandOut(Schema):
    week_start: date
    confirmed_minutes: int
    tentative_minutes: int


class CapacityRoleOut(Schema):
    job_role: ScheduleRoleOut
    cells: list[RoleDemandOut]


class TeamCapacityOut(Schema):
    weeks: list[ScheduleWeekOut]
    people: list[CapacityPersonOut]
    roles: list[CapacityRoleOut]
    totals: list[CapacityCellOut]
    over_allocated: int
    can_manage: bool


class BookingOut(Schema):
    id: uuid.UUID
    membership_id: uuid.UUID | None
    person_name: str
    job_role: ScheduleRoleOut | None
    project_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    work_name: str
    confidence: Confidence
    week_start: date
    minutes: int
    note: str
    override_reason: str
    version: int
    can_edit: bool


class BookingChoiceOut(Schema):
    id: uuid.UUID
    name: str


class BookingOptionsOut(Schema):
    people: list[BookingChoiceOut]
    roles: list[ScheduleRoleOut]
    projects: list[BookingChoiceOut]
    deals: list[BookingChoiceOut]


class BookingIn(Schema):
    membership_id: uuid.UUID | None = None
    job_role_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    confidence: Confidence = "confirmed"
    week_start: date
    weeks: int = 1
    minutes: int
    note: str = Field("", max_length=500)
    override_reason: str = Field("", max_length=500)


class BookingPatch(Schema):
    membership_id: uuid.UUID | None = None
    job_role_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    opportunity_id: uuid.UUID | None = None
    confidence: Confidence | None = None
    week_start: date | None = None
    minutes: int | None = None
    note: str | None = Field(None, max_length=500)
    override_reason: str | None = Field(None, max_length=500)


class BookingSplitIn(Schema):
    minutes: int
    membership_id: uuid.UUID | None = None
    job_role_id: uuid.UUID | None = None
    week_start: date | None = None
    override_reason: str = Field("", max_length=500)


class BookingConfirmIn(Schema):
    opportunity_id: uuid.UUID
    project_id: uuid.UUID
    override_reason: str = Field("", max_length=500)


NULLABLE = {"membership_id", "job_role_id", "project_id", "opportunity_id"}


def _changes(payload: Schema) -> dict[str, Any]:
    """The fields sent; null clears only a person, role, project or deal."""
    sent = payload.model_dump(exclude_unset=True)
    return {k: v for k, v in sent.items() if v is not None or k in NULLABLE}


def _booking(view: bookings.BookingView) -> BookingOut:
    return BookingOut.model_validate(asdict(view))


From = QueryEx[date | None, P(alias="from")]


@router.get("/capacity", response=TeamCapacityOut)
@policy.permission(SCHEDULE_READ)
def capacity(request: HttpRequest, start: From = None, weeks: int = 8) -> TeamCapacityOut:
    """People by week, from the week holding `from` (today by default): capacity after leave, confirmed work, and
    tentative work, which is never added to it (N-11)."""
    view = bookings.capacity(policy.current_actor(request), start, weeks)
    data = asdict(view) | {"weeks": [{"start": a, "end": b} for a, b in view.weeks]}
    return TeamCapacityOut.model_validate(data)


@router.get("/bookings", response=list[BookingOut])
@policy.permission(SCHEDULE_READ)
def list_bookings(request: HttpRequest, start: From = None, weeks: int = 8) -> list[BookingOut]:
    return [_booking(b) for b in bookings.list_bookings(policy.current_actor(request), start, weeks)]


@router.get("/bookings/options", response=BookingOptionsOut)
@policy.permission(SCHEDULE_MANAGE)
def options(request: HttpRequest) -> BookingOptionsOut:
    """The people, roles, projects and deals one may choose when booking."""
    return BookingOptionsOut.model_validate(asdict(bookings.options(policy.current_actor(request))))


@router.post("/bookings", response={201: list[BookingOut]})
@policy.permission(SCHEDULE_MANAGE)
def create(request: HttpRequest, payload: BookingIn) -> Status[list[BookingOut]]:
    """Book the same minutes in each of `weeks` weeks."""
    data = payload.model_dump(exclude={"week_start", "weeks"})
    rows = bookings.create(policy.current_actor(request), data, day=payload.week_start, weeks=payload.weeks)
    return Status(201, [_booking(b) for b in rows])


@router.post("/bookings/confirm", response=list[BookingOut])
@policy.permission(SCHEDULE_MANAGE)
def confirm(request: HttpRequest, payload: BookingConfirmIn) -> list[BookingOut]:
    """Move a won deal's tentative bookings to its project, as confirmed work."""
    rows = bookings.confirm_deal(policy.current_actor(request), payload.opportunity_id, payload.project_id,
                                 payload.override_reason)  # fmt: skip
    return [_booking(b) for b in rows]


@router.patch("/bookings/{booking_id}", response=BookingOut)
@policy.permission(SCHEDULE_MANAGE)
def update(
    request: HttpRequest, response: HttpResponse, booking_id: uuid.UUID, payload: BookingPatch, if_match: IfMatch = None
) -> BookingOut:
    view = bookings.update(policy.current_actor(request), booking_id, _changes(payload), lock=_lock(if_match))
    response["ETag"] = f'"{view.version}"'
    return _booking(view)


@router.post("/bookings/{booking_id}/split", response=list[BookingOut])
@policy.permission(SCHEDULE_MANAGE)
def split(
    request: HttpRequest, booking_id: uuid.UUID, payload: BookingSplitIn, if_match: IfMatch = None
) -> list[BookingOut]:
    """Move part of a booking to another person, role or week."""
    changes = _changes(payload)
    minutes = changes.pop("minutes")
    rows = bookings.split(policy.current_actor(request), booking_id, minutes=minutes, changes=changes,
                          lock=_lock(if_match))  # fmt: skip
    return [_booking(b) for b in rows]


@router.delete("/bookings/{booking_id}", response={204: None})
@policy.permission(SCHEDULE_MANAGE)
def remove(request: HttpRequest, booking_id: uuid.UUID, if_match: IfMatch = None) -> Status[None]:
    bookings.remove(policy.current_actor(request), booking_id, lock=_lock(if_match))
    return Status(204, None)
