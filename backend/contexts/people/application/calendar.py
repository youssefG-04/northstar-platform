"""The working calendar (FR-TEN-04, N-21): work-week policies with start dates, and holidays. What is already in
force is never changed: a new work week starts tomorrow or later, and only future holidays are added or removed. So
any past period is always recalculated with the rules that applied to it."""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any

from django.db import IntegrityError, transaction

from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.calendar import EGYPT_WORK_WEEK, CalendarError, WorkWeek, check_work_week, working_minutes
from ..infrastructure.models import Holiday, WorkWeekPolicy
from .taxonomy import invalid

DEFAULT_SINCE = date(2000, 1, 1)
DEFAULT_MINUTES = 8 * 60


def ensure_default() -> None:
    """Every organization starts with the Egyptian work week (Sunday to Thursday, 8 hours), in force since 2000."""
    if not WorkWeekPolicy.objects.exists():
        try:
            with transaction.atomic():
                WorkWeekPolicy(valid_from=DEFAULT_SINCE, days=sorted(EGYPT_WORK_WEEK),
                               minutes_per_day=DEFAULT_MINUTES).save(force_insert=True)  # fmt: skip
        except IntegrityError:
            pass  # created concurrently


@dataclass(frozen=True)
class WorkWeekView:
    id: uuid.UUID
    valid_from: date
    days: list[int]
    minutes_per_day: int
    in_force_since: bool  # already started: immutable


def _today() -> date:
    return clock.now().date()


def list_work_weeks() -> list[WorkWeekView]:
    ensure_default()
    today = _today()
    return [
        WorkWeekView(p.id, p.valid_from, sorted(p.days), p.minutes_per_day, p.valid_from <= today)
        for p in WorkWeekPolicy.objects.order_by("valid_from")
    ]


def add_work_week(actor: Actor, data: Mapping[str, Any]) -> WorkWeekView:
    ensure_default()
    try:
        valid_from = date.fromisoformat(str(data["valid_from"]))
    except (KeyError, ValueError):
        raise invalid(("valid_from", "invalid_date")) from None
    try:
        minutes = int(data.get("minutes_per_day") or 0)
        days = check_work_week([int(d) for d in data.get("days") or []], minutes)
    except CalendarError as exc:
        raise invalid(("days" if str(exc) == "invalid_days" else "minutes_per_day", str(exc))) from None
    except (TypeError, ValueError):
        raise invalid(("days", "invalid_days")) from None
    if valid_from <= _today():
        raise invalid(("valid_from", "must_be_future"))  # N-21: what is in force does not change
    policy = WorkWeekPolicy(valid_from=valid_from, days=sorted(days), minutes_per_day=minutes,
                            created_by_id=actor.membership_id)  # fmt: skip
    try:
        with transaction.atomic():
            policy.save(force_insert=True)
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "valid_from", "code": "duplicate"}]) from None
    audit.record("people.work_week.added", "work_week", policy.id,
                 {"valid_from": valid_from.isoformat(), "days": policy.days, "minutes_per_day": policy.minutes_per_day},
                 actor_id=actor.identity_id)  # fmt: skip
    return next(w for w in list_work_weeks() if w.id == policy.id)


def remove_work_week(actor: Actor, policy_id: uuid.UUID) -> None:
    policy = WorkWeekPolicy.objects.filter(id=policy_id).first()
    if policy is None:
        raise Problem("not_found")
    if policy.valid_from <= _today():
        raise Problem("state.invalid_transition", "A work week already in force cannot be removed.")
    policy.delete()
    audit.record("people.work_week.removed", "work_week", policy_id, {"valid_from": policy.valid_from.isoformat()},
                 actor_id=actor.identity_id)  # fmt: skip


@dataclass(frozen=True)
class HolidayView:
    id: uuid.UUID
    date: date
    name_en: str
    name_ar: str
    past: bool


def list_holidays(year: int | None = None) -> list[HolidayView]:
    rows = Holiday.objects.order_by("date")
    if year:
        rows = rows.filter(date__year=year)
    today = _today()
    return [HolidayView(h.id, h.date, h.name_en, h.name_ar, h.date <= today) for h in rows]


def add_holiday(actor: Actor, data: Mapping[str, Any]) -> HolidayView:
    try:
        day = date.fromisoformat(str(data["date"]))
    except (KeyError, ValueError):
        raise invalid(("date", "invalid_date")) from None
    en, ar = str(data.get("name_en") or "").strip()[:120], str(data.get("name_ar") or "").strip()[:120]
    if not (en or ar):
        raise invalid(("name_en", "name_required"))
    if day <= _today():
        raise invalid(("date", "must_be_future"))  # N-21: past capacity never changes
    holiday = Holiday(date=day, name_en=en, name_ar=ar)
    try:
        with transaction.atomic():
            holiday.save(force_insert=True)
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "date", "code": "duplicate"}]) from None
    audit.record("people.holiday.added", "holiday", holiday.id, {"date": day.isoformat(), "name_en": en},
                 actor_id=actor.identity_id)  # fmt: skip
    return HolidayView(holiday.id, day, en, ar, False)


def remove_holiday(actor: Actor, holiday_id: uuid.UUID) -> None:
    holiday = Holiday.objects.filter(id=holiday_id).first()
    if holiday is None:
        raise Problem("not_found")
    if holiday.date <= _today():
        raise Problem("state.invalid_transition", "A past holiday cannot be removed.")
    holiday.delete()
    audit.record("people.holiday.removed", "holiday", holiday_id, {"date": holiday.date.isoformat()},
                 actor_id=actor.identity_id)  # fmt: skip


def policies() -> list[WorkWeek]:
    ensure_default()
    return [WorkWeek(p.valid_from, frozenset(p.days), p.minutes_per_day) for p in WorkWeekPolicy.objects.all()]


def holidays_between(start: date, end: date) -> Iterable[date]:
    return Holiday.objects.filter(date__gte=start, date__lte=end).values_list("date", flat=True)


def capacity_minutes(start: date, end: date, capacity_percent: int = 100) -> int:
    """Working minutes of one person in a period, with the calendar in force on each day (N-21)."""
    try:
        return working_minutes(policies(), set(holidays_between(start, end)), start, end, capacity_percent)
    except CalendarError as exc:
        raise invalid(("to", str(exc))) from None
