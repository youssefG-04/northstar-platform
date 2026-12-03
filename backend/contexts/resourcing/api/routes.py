"""Time API (S1.6a): one's week, time entries, the timer, and timesheets (submit, recall, reopen; decided in the
approvals inbox). Thin: the application layer holds the rules (D-8, N-3, SOD-1)."""

import re
import uuid
from dataclasses import asdict
from datetime import date, datetime
from typing import Literal

from django.http import HttpRequest, HttpResponse
from ninja import Field, Router, Schema
from ninja.params import HeaderEx, P, QueryEx

from contexts.iam import policy

from ..application import time
from ..policies import TIME_APPROVE, TIME_ENTRY, TIME_READ

router = Router(tags=["time"])
IfMatch = HeaderEx[str | None, P(alias="If-Match")]
TASKS_READ = "delivery.tasks:read"


def _lock(if_match: str | None) -> int | None:
    if if_match is None:
        return None
    match = re.fullmatch(r'\s*(?:W/)?"?(\d{1,9})"?\s*', if_match)
    return int(match.group(1)) if match else -1


# schemas -----------------------------------------------------------------------------------------------------


class TimeDayOut(Schema):
    date: date
    working: bool
    holiday: bool
    leave: Literal["", "full", "half"]
    minutes: int


class TimeCellOut(Schema):
    date: date
    minutes: int
    note: str


class TimeLineOut(Schema):
    task_id: uuid.UUID
    task_title: str
    task_status: str
    project_id: uuid.UUID | None
    project_name: str
    billable: bool
    can_bill: bool
    minutes: int
    cells: list[TimeCellOut]


class TimeTaskOptionOut(Schema):
    task_id: uuid.UUID
    task_title: str
    project_name: str
    can_bill: bool


class TimesheetOut(Schema):
    id: uuid.UUID | None
    membership_id: uuid.UUID
    person_name: str
    week_start: date
    week_end: date
    status: Literal["open", "submitted", "approved", "rejected"]
    version: int
    submitted_at: datetime | None
    decided_at: datetime | None
    decided_by_name: str
    decision_comment: str
    reopen_reason: str
    days: list[TimeDayOut]
    lines: list[TimeLineOut]
    total_minutes: int
    billable_minutes: int
    capacity_minutes: int
    leave_minutes: int
    can_edit: bool
    can_submit: bool
    can_recall: bool
    can_reopen: bool
    can_decide: bool
    approval_id: uuid.UUID | None
    options: list[TimeTaskOptionOut]


class TimesheetRowOut(Schema):
    id: uuid.UUID
    membership_id: uuid.UUID
    person_name: str
    week_start: date
    status: str
    total_minutes: int
    billable_minutes: int
    submitted_at: datetime | None


class TimeEntryIn(Schema):
    task_id: uuid.UUID
    date: date
    minutes: int = Field(..., ge=0, le=24 * 60)
    billable: bool | None = None
    note: str | None = Field(None, max_length=500)
    add: bool = False  # add to the day's minutes instead of replacing them
    own: bool = False  # one's own time only (the week grid), never a colleague's


class TimesheetSubmitIn(Schema):
    week_start: date


class TimesheetReopenIn(Schema):
    reason: str = Field("", max_length=2000)


class TaskTimePersonOut(Schema):
    membership_id: uuid.UUID
    name: str
    minutes: int


class TaskTimeOut(Schema):
    task_id: uuid.UUID
    minutes: int
    billable_minutes: int
    approved_minutes: int
    can_log: bool
    people: list[TaskTimePersonOut]


class TimerOut(Schema):
    task_id: uuid.UUID
    task_title: str
    project_name: str
    started_at: datetime


class TimerStateOut(Schema):
    timer: TimerOut | None


class TimerStartIn(Schema):
    task_id: uuid.UUID
    today: date | None = None  # where the person is; a running timer is saved on it


class TimerStopIn(Schema):
    discard: bool = False
    today: date | None = None


def _sheet(view: time.TimesheetView, response: HttpResponse) -> TimesheetOut:
    response["ETag"] = f'"{view.version}"'
    return TimesheetOut.model_validate(asdict(view))


def _timer(view: time.TimerView | None) -> TimerStateOut:
    return TimerStateOut(timer=TimerOut.model_validate(asdict(view)) if view else None)


# one's week ---------------------------------------------------------------------------------------------------


@router.get("/time/week", response=TimesheetOut)
@policy.permission(TIME_ENTRY)
def my_week(
    request: HttpRequest, response: HttpResponse, day: QueryEx[date | None, P(alias="date")] = None
) -> TimesheetOut:
    """The week holding `date` (today by default): days of the work week, lines by task, totals and capacity."""
    return _sheet(time.my_week(policy.current_actor(request), day), response)


@router.put("/time/entries", response=TimesheetOut)
@policy.permission(TIME_ENTRY)
def log_time(request: HttpRequest, response: HttpResponse, payload: TimeEntryIn) -> TimesheetOut:
    """D-8: set (or add to) a task's minutes on a day for its assignee (0 removes them); answers with that person's
    week."""
    view = time.log_time(policy.current_actor(request), task_id=payload.task_id, day=payload.date,
                         minutes=payload.minutes, billable=payload.billable, note=payload.note,
                         add=payload.add, own=payload.own)  # fmt: skip
    return _sheet(view, response)


@router.post("/time/week/submit", response=TimesheetOut)
@policy.permission(TIME_ENTRY)
def submit_week(
    request: HttpRequest, response: HttpResponse, payload: TimesheetSubmitIn, if_match: IfMatch = None
) -> TimesheetOut:
    """Send one's week for approval (If-Match: the week's version, 0 before anything was logged)."""
    view = time.submit_week(policy.current_actor(request), payload.week_start, lock=_lock(if_match))
    return _sheet(view, response)


@router.get("/time/tasks/{task_id}", response=TaskTimeOut)
@policy.permission(TASKS_READ, TIME_READ)
def task_time(request: HttpRequest, task_id: uuid.UUID) -> TaskTimeOut:
    """A task's actual time, from its entries."""
    return TaskTimeOut.model_validate(asdict(time.task_time(policy.current_actor(request), task_id)))


# timer ----------------------------------------------------------------------------------------------------------


@router.get("/time/timer", response=TimerStateOut)
@policy.permission(TIME_ENTRY)
def get_timer(request: HttpRequest) -> TimerStateOut:
    return _timer(time.get_timer(policy.current_actor(request)))


@router.post("/time/timer", response=TimerStateOut)
@policy.permission(TIME_ENTRY)
def start_timer(request: HttpRequest, payload: TimerStartIn) -> TimerStateOut:
    """Start a timer on one's own task (a running one is stopped and saved first)."""
    return _timer(time.start_timer(policy.current_actor(request), payload.task_id, day=payload.today))


@router.post("/time/timer/stop", response=TimerStateOut)
@policy.permission(TIME_ENTRY)
def stop_timer(request: HttpRequest, payload: TimerStopIn) -> TimerStateOut:
    """Add the elapsed time to today's entry for the task, or discard it."""
    time.stop_timer(policy.current_actor(request), discard=payload.discard, day=payload.today)
    return TimerStateOut(timer=None)


# timesheets -----------------------------------------------------------------------------------------------------


@router.get("/timesheets", response=list[TimesheetRowOut])
@policy.permission(TIME_READ)
def list_timesheets(
    request: HttpRequest,
    status: QueryEx[Literal["", "open", "submitted", "approved", "rejected"], P(alias="filter[status]")] = "",
    week: QueryEx[date | None, P(alias="filter[week]")] = None,
) -> list[TimesheetRowOut]:
    rows = time.list_timesheets(policy.current_actor(request), status=status, week_start=week)
    return [TimesheetRowOut.model_validate(asdict(r)) for r in rows]


@router.get("/timesheets/{timesheet_id}", response=TimesheetOut)
@policy.permission(TIME_READ)
def get_timesheet(request: HttpRequest, response: HttpResponse, timesheet_id: uuid.UUID) -> TimesheetOut:
    return _sheet(time.get_timesheet(policy.current_actor(request), timesheet_id), response)


@router.post("/timesheets/{timesheet_id}/recall", response=TimesheetOut)
@policy.permission(TIME_ENTRY)
def recall(
    request: HttpRequest, response: HttpResponse, timesheet_id: uuid.UUID, if_match: IfMatch = None
) -> TimesheetOut:
    """Take one's submitted week back before it is decided."""
    return _sheet(time.recall(policy.current_actor(request), timesheet_id, lock=_lock(if_match)), response)


@router.post("/timesheets/{timesheet_id}/reopen", response=TimesheetOut)
@policy.permission(TIME_APPROVE)
def reopen(
    request: HttpRequest,
    response: HttpResponse,
    timesheet_id: uuid.UUID,
    payload: TimesheetReopenIn,
    if_match: IfMatch = None,
) -> TimesheetOut:
    """N-3: reopen an approved week, with a reason (audited)."""
    view = time.reopen(policy.current_actor(request), timesheet_id, reason=payload.reason, lock=_lock(if_match))
    return _sheet(view, response)
