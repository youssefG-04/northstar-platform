"""People API (S1.1): directory, profiles (masked by class; ST-AUTHZ-05), skills, capacity, compensation, the
taxonomy and the working calendar. Thin: the application layer holds the rules."""

import re
import uuid
from dataclasses import asdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from django.http import HttpRequest, HttpResponse
from ninja import Field, Router, Schema
from ninja.params import HeaderEx, P, QueryEx
from ninja.responses import Status

from contexts.iam import policy
from kernel import clock

from ..application import calendar, compensation, leave, profiles, taxonomy
from ..policies import CALENDAR_MANAGE, COMP_MANAGE, COMP_READ, PROFILES_MANAGE, PROFILES_READ, SKILLS_MANAGE

router = Router(tags=["people"])
IfMatch = HeaderEx[str | None, P(alias="If-Match")]


def _lock(if_match: str | None) -> int | None:
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


# schemas -----------------------------------------------------------------------------------------------------------


class PeopleRefOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str


class ProfileManagerOut(Schema):
    id: uuid.UUID
    name: str


class DirectoryEntryOut(Schema):
    membership_id: uuid.UUID
    name: str
    email: str
    employee_number: str
    position: PeopleRefOut | None
    seniority: PeopleRefOut | None
    unit: PeopleRefOut | None
    manager_name: str
    employment_type: str


class SkillLevelOut(Schema):
    skill_id: uuid.UUID
    name_en: str
    name_ar: str
    level: int
    assessed_by: str
    assessed_at: datetime


class ProfileOut(Schema):
    """Personal fields (class PERS) are present only for readers with the class; otherwise omitted, not null."""

    membership_id: uuid.UUID
    name: str
    email: str
    position: PeopleRefOut | None
    seniority: PeopleRefOut | None
    manager: ProfileManagerOut | None
    unit: PeopleRefOut | None
    employee_number: str
    employment_type: str
    work_mode: str
    start_date: date | None
    end_date: date | None
    capacity_percent: int
    work_phone: str
    legal_entity_id: uuid.UUID | None
    skills: list[SkillLevelOut]
    version: int
    can_edit: bool
    can_assess: bool
    personal_visible: bool
    birth_date: date | None = None
    personal_email: str | None = None
    personal_phone: str | None = None
    address: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    national_id: str | None = None
    passport_number: str | None = None


class ProfilePatch(Schema):
    employee_number: str | None = Field(None, max_length=40)
    position_id: uuid.UUID | None = None
    seniority_id: uuid.UUID | None = None
    manager_id: uuid.UUID | None = None
    employment_type: Literal["full_time", "part_time", "contractor", "intern"] | None = None
    work_mode: Literal["office", "remote", "hybrid"] | None = None
    start_date: date | None = None
    end_date: date | None = None
    capacity_percent: int | None = Field(None, ge=0, le=100)
    work_phone: str | None = Field(None, max_length=40)
    legal_entity_id: uuid.UUID | None = None
    birth_date: date | None = None
    personal_email: str | None = Field(None, max_length=254)
    personal_phone: str | None = Field(None, max_length=40)
    address: str | None = Field(None, max_length=2000)
    emergency_contact_name: str | None = Field(None, max_length=200)
    emergency_contact_phone: str | None = Field(None, max_length=40)
    national_id: str | None = Field(None, max_length=40)
    passport_number: str | None = Field(None, max_length=40)


class SkillLevelIn(Schema):
    skill_id: uuid.UUID
    level: int = Field(ge=1, le=5)


class SkillsIn(Schema):
    skills: list[SkillLevelIn] = Field(max_length=100)


class CapacityOut(Schema):
    membership_id: uuid.UUID
    from_: date = Field(alias="from")
    to: date
    minutes: int
    leave_minutes: int
    capacity_percent: int


class PayOut(Schema):
    id: uuid.UUID
    amount_minor: int
    currency: str
    period: str
    effective_from: date
    reason: str
    recorded_by: str
    created_at: datetime


class PayIn(Schema):
    amount_minor: int = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    period: Literal["monthly", "annual", "hourly"]
    effective_from: date
    reason: str = Field("", max_length=300)


class SkillOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    category: str
    archived: bool


class SkillIn(Schema):
    name_en: str = Field("", max_length=120)
    name_ar: str = Field("", max_length=120)
    category: str = Field("", max_length=80)
    archived: bool | None = None


class PositionOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    required_skill_ids: list[uuid.UUID]
    archived: bool


class PositionIn(Schema):
    name_en: str = Field("", max_length=120)
    name_ar: str = Field("", max_length=120)
    required_skill_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    archived: bool | None = None


class SeniorityOut(Schema):
    id: uuid.UUID
    name_en: str
    name_ar: str
    rank: int
    archived: bool


class SeniorityIn(Schema):
    name_en: str = Field("", max_length=120)
    name_ar: str = Field("", max_length=120)
    rank: int = Field(0, ge=0, le=100)
    archived: bool | None = None


class WorkWeekOut(Schema):
    id: uuid.UUID
    valid_from: date
    days: list[int]
    minutes_per_day: int
    in_force_since: bool


class WorkWeekIn(Schema):
    valid_from: date
    days: list[int] = Field(min_length=1, max_length=7)
    minutes_per_day: int = Field(ge=60, le=960)


class HolidayOut(Schema):
    id: uuid.UUID
    date: date
    name_en: str
    name_ar: str
    past: bool
    legal_entity_id: uuid.UUID | None


class HolidayIn(Schema):
    date: date
    name_en: str = Field("", max_length=120)
    name_ar: str = Field("", max_length=120)
    legal_entity_id: uuid.UUID | None = None


def _out[T: Schema](model: type[T], value: Any) -> T:
    return model.model_validate(asdict(value) if not isinstance(value, dict) else value)


def _profile_out(view: dict[str, Any], response: HttpResponse) -> ProfileOut:
    response["ETag"] = f'"{view["version"]}"'
    response["Cache-Control"] = "private, no-store"  # may carry personal data
    return ProfileOut.model_validate(view)


# directory and profiles --------------------------------------------------------------------------------------------


@router.get("/people", response=list[DirectoryEntryOut])
@policy.permission(PROFILES_READ)
def list_people(
    request: HttpRequest, q: str = "", unit_id: QueryEx[uuid.UUID | None, P(alias="filter[unit_id]")] = None
) -> list[DirectoryEntryOut]:
    return [
        _out(DirectoryEntryOut, p) for p in profiles.list_people(policy.current_actor(request), q=q, unit_id=unit_id)
    ]


@router.get("/people/{membership_id}", response=ProfileOut, exclude_unset=True)
@policy.permission(PROFILES_READ)
def get_profile(request: HttpRequest, response: HttpResponse, membership_id: uuid.UUID) -> ProfileOut:
    return _profile_out(profiles.get_profile(policy.current_actor(request), membership_id), response)


@router.patch("/people/{membership_id}", response=ProfileOut, exclude_unset=True)
@policy.permission(PROFILES_MANAGE)
def update_profile(
    request: HttpRequest, response: HttpResponse, membership_id: uuid.UUID, payload: ProfilePatch,
    if_match: IfMatch = None,
) -> ProfileOut:  # fmt: skip
    data = payload.model_dump(exclude_unset=True)
    for name in ("start_date", "end_date", "birth_date"):
        if data.get(name):
            data[name] = data[name].isoformat()
    view = profiles.update_profile(policy.current_actor(request), membership_id, data, lock=_lock(if_match))
    return _profile_out(view, response)


@router.put("/people/{membership_id}/skills", response=ProfileOut, exclude_unset=True)
@policy.permission(SKILLS_MANAGE)
def set_skills(request: HttpRequest, response: HttpResponse, membership_id: uuid.UUID, payload: SkillsIn) -> ProfileOut:
    levels = [{"skill_id": s.skill_id, "level": s.level} for s in payload.skills]
    return _profile_out(profiles.set_skills(policy.current_actor(request), membership_id, levels), response)


@router.get("/people/{membership_id}/capacity", response=CapacityOut, by_alias=True)
@policy.permission(PROFILES_READ)
def get_capacity(
    request: HttpRequest, membership_id: uuid.UUID, start: QueryEx[date | None, P(alias="from")] = None,
    end: QueryEx[date | None, P(alias="to")] = None,
) -> dict[str, Any]:  # fmt: skip
    """Working minutes in a period (default: the current month). Optional parameters, so a caller without access
    is refused by the policy check before any validation (no difference between 403 and 422)."""
    today = clock.now().date()
    first = start or today.replace(day=1)
    last = end or (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return profiles.capacity(policy.current_actor(request), membership_id, first, last)


@router.get("/people/{membership_id}/compensation", response=list[PayOut])
@policy.permission(COMP_READ)
def list_compensation(request: HttpRequest, response: HttpResponse, membership_id: uuid.UUID) -> list[PayOut]:
    response["Cache-Control"] = "private, no-store"
    return [_out(PayOut, p) for p in compensation.history(policy.current_actor(request), membership_id)]


@router.post("/people/{membership_id}/compensation", response={201: list[PayOut]})
@policy.permission(COMP_MANAGE)
def record_compensation(
    request: HttpRequest, response: HttpResponse, membership_id: uuid.UUID, payload: PayIn
) -> Status[list[PayOut]]:
    response["Cache-Control"] = "private, no-store"
    data = {**payload.model_dump(), "effective_from": payload.effective_from.isoformat()}
    rows = compensation.record(policy.current_actor(request), membership_id, data)
    return Status(201, [_out(PayOut, p) for p in rows])


# taxonomy ----------------------------------------------------------------------------------------------------------


@router.get("/people-settings/skills", response=list[SkillOut])
@policy.member()
def list_skills(request: HttpRequest) -> list[SkillOut]:
    return [_out(SkillOut, s) for s in taxonomy.list_skills()]


@router.post("/people-settings/skills", response={201: SkillOut})
@policy.permission(SKILLS_MANAGE)
def create_skill(request: HttpRequest, payload: SkillIn) -> Status[SkillOut]:
    return Status(201, _out(SkillOut, taxonomy.save_skill(policy.current_actor(request), None, payload.model_dump())))


@router.patch("/people-settings/skills/{skill_id}", response=SkillOut)
@policy.permission(SKILLS_MANAGE)
def update_skill(request: HttpRequest, skill_id: uuid.UUID, payload: SkillIn) -> SkillOut:
    return _out(SkillOut, taxonomy.save_skill(policy.current_actor(request), skill_id, payload.model_dump()))


@router.get("/people-settings/positions", response=list[PositionOut])
@policy.member()
def list_positions(request: HttpRequest) -> list[PositionOut]:
    return [_out(PositionOut, p) for p in taxonomy.list_positions()]


@router.post("/people-settings/positions", response={201: PositionOut})
@policy.permission(PROFILES_MANAGE)
def create_position(request: HttpRequest, payload: PositionIn) -> Status[PositionOut]:
    view = taxonomy.save_position(policy.current_actor(request), None, payload.model_dump())
    return Status(201, _out(PositionOut, view))


@router.put("/people-settings/positions/{position_id}", response=PositionOut)
@policy.permission(PROFILES_MANAGE)
def update_position(request: HttpRequest, position_id: uuid.UUID, payload: PositionIn) -> PositionOut:
    return _out(PositionOut, taxonomy.save_position(policy.current_actor(request), position_id, payload.model_dump()))


@router.get("/people-settings/seniorities", response=list[SeniorityOut])
@policy.member()
def list_seniorities(request: HttpRequest) -> list[SeniorityOut]:
    return [_out(SeniorityOut, s) for s in taxonomy.list_seniorities()]


@router.post("/people-settings/seniorities", response={201: SeniorityOut})
@policy.permission(PROFILES_MANAGE)
def create_seniority(request: HttpRequest, payload: SeniorityIn) -> Status[SeniorityOut]:
    view = taxonomy.save_seniority(policy.current_actor(request), None, payload.model_dump())
    return Status(201, _out(SeniorityOut, view))


@router.patch("/people-settings/seniorities/{seniority_id}", response=SeniorityOut)
@policy.permission(PROFILES_MANAGE)
def update_seniority(request: HttpRequest, seniority_id: uuid.UUID, payload: SeniorityIn) -> SeniorityOut:
    return _out(
        SeniorityOut, taxonomy.save_seniority(policy.current_actor(request), seniority_id, payload.model_dump())
    )


# working calendar (FR-TEN-04, N-21) ------------------------------------------------------------------------------


@router.get("/calendar/work-weeks", response=list[WorkWeekOut])
@policy.member()
def list_work_weeks(request: HttpRequest) -> list[WorkWeekOut]:
    return [_out(WorkWeekOut, w) for w in calendar.list_work_weeks()]


@router.post("/calendar/work-weeks", response={201: WorkWeekOut})
@policy.permission(CALENDAR_MANAGE)
def add_work_week(request: HttpRequest, payload: WorkWeekIn) -> Status[WorkWeekOut]:
    data = {**payload.model_dump(), "valid_from": payload.valid_from.isoformat()}
    return Status(201, _out(WorkWeekOut, calendar.add_work_week(policy.current_actor(request), data)))


@router.delete("/calendar/work-weeks/{policy_id}", response={204: None})
@policy.permission(CALENDAR_MANAGE)
def remove_work_week(request: HttpRequest, policy_id: uuid.UUID) -> Status[None]:
    calendar.remove_work_week(policy.current_actor(request), policy_id)
    return Status(204, None)


@router.get("/calendar/holidays", response=list[HolidayOut])
@policy.member()
def list_holidays(request: HttpRequest, year: int | None = None) -> list[HolidayOut]:
    return [_out(HolidayOut, h) for h in calendar.list_holidays(year)]


@router.post("/calendar/holidays", response={201: HolidayOut})
@policy.permission(CALENDAR_MANAGE)
def add_holiday(request: HttpRequest, payload: HolidayIn) -> Status[HolidayOut]:
    data = {
        **payload.model_dump(),
        "date": payload.date.isoformat(),
        "legal_entity_id": str(payload.legal_entity_id) if payload.legal_entity_id else None,
    }
    return Status(201, _out(HolidayOut, calendar.add_holiday(policy.current_actor(request), data)))


@router.delete("/calendar/holidays/{holiday_id}", response={204: None})
@policy.permission(CALENDAR_MANAGE)
def remove_holiday(request: HttpRequest, holiday_id: uuid.UUID) -> Status[None]:
    calendar.remove_holiday(policy.current_actor(request), holiday_id)
    return Status(204, None)


# leave (S1.2) ----------------------------------------------------------------------------------------------------

LEAVE_REQUEST = leave.REQUEST
LEAVE_APPROVE = leave.APPROVE


class LeavePolicyOut(Schema):
    id: uuid.UUID
    valid_from: date
    tiers: list[dict[str, Any]]
    carryover_cap: Decimal


class LeaveTypeOut(Schema):
    id: uuid.UUID
    code: str
    name_en: str
    name_ar: str
    paid: bool
    needs_balance: bool
    deducts_from: str
    counts: str
    max_per_request: Decimal | None
    yearly_cap: Decimal | None
    sensitive: bool
    legal_note: str
    archived: bool
    policies: list[LeavePolicyOut]


class LeaveTypeIn(Schema):
    code: str = Field("", max_length=30)
    name_en: str = Field("", max_length=120)
    name_ar: str = Field("", max_length=120)
    paid: bool | None = None
    needs_balance: bool | None = None
    deducts_from: str | None = Field(None, max_length=30)
    counts: Literal["working", "calendar"] | None = None
    max_per_request: Decimal | None = None
    yearly_cap: Decimal | None = None
    sensitive: bool | None = None
    archived: bool | None = None


class TierIn(Schema):
    days: Decimal = Field(ge=0, le=365)
    years: int = Field(0, ge=0, le=60)
    age: int | None = Field(None, ge=16, le=80)


class LeavePolicyIn(Schema):
    valid_from: date
    tiers: list[TierIn] = Field(min_length=1, max_length=10)
    carryover_cap: Decimal = Field(Decimal(0), ge=0, le=365)


class BalanceOut(Schema):
    leave_type_id: uuid.UUID
    code: str
    name_en: str
    name_ar: str
    year: int
    granted: Decimal
    used: Decimal
    pending: Decimal
    available: Decimal


class LeaveIn(Schema):
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    start_half: bool = False
    end_half: bool = False
    units: Decimal | None = None
    reason: str = Field("", max_length=2000)


class LeavePreviewOut(Schema):
    units: Decimal
    per_year: dict[str, Decimal]
    available_after: Decimal | None
    problems: list[str]


class LeaveRequestOut(Schema):
    id: uuid.UUID
    membership_id: uuid.UUID
    person: str
    leave_type_id: uuid.UUID
    type_name_en: str
    type_name_ar: str
    start_date: date
    end_date: date
    start_half: bool
    end_half: bool
    units: Decimal
    status: str
    reason: str | None
    created_at: datetime
    can_cancel: bool
    approval_id: uuid.UUID | None


class CancelIn(Schema):
    reason: str = Field("", max_length=500)


class AdjustmentIn(Schema):
    leave_type_id: uuid.UUID
    year: int = Field(ge=2000, le=2100)
    units: Decimal
    note: str = Field(min_length=1, max_length=300)


def _leave_data(payload: LeaveIn) -> dict[str, Any]:
    data = payload.model_dump()
    data["start_date"], data["end_date"] = payload.start_date.isoformat(), payload.end_date.isoformat()
    data["leave_type_id"] = str(payload.leave_type_id)
    return data


@router.get("/leave/types", response=list[LeaveTypeOut])
@policy.member()
def list_leave_types(request: HttpRequest) -> list[LeaveTypeOut]:
    return [_out(LeaveTypeOut, t) for t in leave.list_types()]


@router.post("/leave/types", response={201: LeaveTypeOut})
@policy.permission(PROFILES_MANAGE, CALENDAR_MANAGE)
def create_leave_type(request: HttpRequest, payload: LeaveTypeIn) -> Status[LeaveTypeOut]:
    view = leave.save_type(policy.current_actor(request), None, payload.model_dump(exclude_unset=True))
    return Status(201, _out(LeaveTypeOut, view))


@router.patch("/leave/types/{type_id}", response=LeaveTypeOut)
@policy.permission(PROFILES_MANAGE, CALENDAR_MANAGE)
def update_leave_type(request: HttpRequest, type_id: uuid.UUID, payload: LeaveTypeIn) -> LeaveTypeOut:
    return _out(
        LeaveTypeOut, leave.save_type(policy.current_actor(request), type_id, payload.model_dump(exclude_unset=True))
    )


@router.post("/leave/types/{type_id}/policies", response={201: LeaveTypeOut})
@policy.permission(PROFILES_MANAGE, CALENDAR_MANAGE)
def add_leave_policy(request: HttpRequest, type_id: uuid.UUID, payload: LeavePolicyIn) -> Status[LeaveTypeOut]:
    data = {"valid_from": payload.valid_from.isoformat(), "carryover_cap": str(payload.carryover_cap),
            "tiers": [t.model_dump(exclude_none=True) for t in payload.tiers]}  # fmt: skip
    return Status(201, _out(LeaveTypeOut, leave.add_policy(policy.current_actor(request), type_id, data)))


@router.get("/leave/balances", response=list[BalanceOut])
@policy.permission(LEAVE_REQUEST, LEAVE_APPROVE)
def leave_balances(
    request: HttpRequest, membership_id: QueryEx[uuid.UUID | None, P(alias="filter[membership_id]")] = None,
    year: int | None = None,
) -> list[BalanceOut]:  # fmt: skip
    return [_out(BalanceOut, b) for b in leave.balances(policy.current_actor(request), membership_id, year)]


@router.post("/leave/preview", response=LeavePreviewOut)
@policy.permission(LEAVE_REQUEST)
def preview_leave(request: HttpRequest, payload: LeaveIn) -> LeavePreviewOut:
    """Counted days, the split by year and what would be left, before asking (A-7)."""
    return _out(LeavePreviewOut, leave.preview(policy.current_actor(request), _leave_data(payload)))


@router.get("/leave/requests", response=list[LeaveRequestOut])
@policy.permission(LEAVE_REQUEST, LEAVE_APPROVE)
def my_leave(request: HttpRequest) -> list[LeaveRequestOut]:
    return [_out(LeaveRequestOut, r) for r in leave.my_requests(policy.current_actor(request))]


@router.post("/leave/requests", response={201: LeaveRequestOut})
@policy.permission(LEAVE_REQUEST)
def request_leave(request: HttpRequest, payload: LeaveIn) -> Status[LeaveRequestOut]:
    actor = policy.current_actor(request)
    request_id = leave.request_leave(actor, _leave_data(payload))
    return Status(201, _out(LeaveRequestOut, leave.get_request(actor, request_id)))


@router.get("/leave/team", response=list[LeaveRequestOut])
@policy.permission(LEAVE_APPROVE)
def team_leave(
    request: HttpRequest, start: QueryEx[date | None, P(alias="from")] = None,
    end: QueryEx[date | None, P(alias="to")] = None,
) -> list[LeaveRequestOut]:  # fmt: skip
    """Who is off: pending and approved leave of the people one may approve."""
    return [_out(LeaveRequestOut, r) for r in leave.team_requests(policy.current_actor(request), start=start, end=end)]


@router.get("/leave/requests/{request_id}", response=LeaveRequestOut)
@policy.permission(LEAVE_REQUEST, LEAVE_APPROVE)
def get_leave(request: HttpRequest, request_id: uuid.UUID) -> LeaveRequestOut:
    return _out(LeaveRequestOut, leave.get_request(policy.current_actor(request), request_id))


@router.post("/leave/requests/{request_id}/cancel", response=LeaveRequestOut)
@policy.permission(LEAVE_REQUEST, LEAVE_APPROVE)
def cancel_leave(request: HttpRequest, request_id: uuid.UUID, payload: CancelIn) -> LeaveRequestOut:
    actor = policy.current_actor(request)
    leave.cancel(actor, request_id, payload.reason)
    return _out(LeaveRequestOut, leave.get_request(actor, request_id))


@router.post("/leave/adjustments/{membership_id}", response={201: list[BalanceOut]})
@policy.permission(LEAVE_APPROVE)
def adjust_leave(request: HttpRequest, membership_id: uuid.UUID, payload: AdjustmentIn) -> Status[list[BalanceOut]]:
    data = {"leave_type_id": str(payload.leave_type_id), "year": payload.year, "units": str(payload.units),
            "note": payload.note}  # fmt: skip
    rows = leave.adjust(policy.current_actor(request), membership_id, data)
    return Status(201, [_out(BalanceOut, b) for b in rows])
