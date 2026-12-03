"""Working time (FR-TEN-04, N-21): the work-week policy and holidays in force on each day decide capacity, so a
recalculation of a past period uses the rules of that period, whatever changed since."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = range(7)  # Python's: Monday = 0 ... Sunday = 6
EGYPT_WORK_WEEK = frozenset({6, 0, 1, 2, 3})  # Sunday to Thursday
MAX_RANGE_DAYS = 3 * 366


class CalendarError(ValueError):
    """The message is the error code."""


@dataclass(frozen=True)
class WorkWeek:
    valid_from: date
    days: frozenset[int]
    minutes_per_day: int


def check_work_week(days: Iterable[int], minutes_per_day: int) -> frozenset[int]:
    chosen = frozenset(days)
    if not chosen or not chosen <= set(WEEKDAYS):
        raise CalendarError("invalid_days")
    if not 60 <= minutes_per_day <= 16 * 60:
        raise CalendarError("invalid_hours")
    return chosen


def policy_on(policies: Sequence[WorkWeek], day: date) -> WorkWeek | None:
    """The policy in force on a day: the latest one that started on or before it."""
    current = None
    for p in sorted(policies, key=lambda p: p.valid_from):
        if p.valid_from <= day:
            current = p
    return current


def working_minutes(
    policies: Sequence[WorkWeek], holidays: Iterable[date], start: date, end: date, capacity_percent: int = 100
) -> int:
    """Working minutes from `start` to `end` inclusive. Each day uses the policy in force that day (N-21); holidays
    and days before the first policy count zero. Part-time people get their percentage of each working day."""
    if end < start:
        raise CalendarError("ends_before_start")
    if (end - start).days > MAX_RANGE_DAYS:
        raise CalendarError("range_too_long")
    if not 0 <= capacity_percent <= 100:
        raise CalendarError("invalid_capacity")
    off = set(holidays)
    ordered = sorted(policies, key=lambda p: p.valid_from)
    total, day = 0, start
    while day <= end:
        policy = policy_on(ordered, day)
        if policy and day.weekday() in policy.days and day not in off:
            total += policy.minutes_per_day
        day += timedelta(days=1)
    return total * capacity_percent // 100


def week_start(policy: WorkWeek | None, day: date) -> date:
    """The first day of the timesheet week holding `day`: the first working day after a non-working one (Sunday for
    Sunday to Thursday). A seven-day work week, or no policy, starts on Monday."""
    days = policy.days if policy else frozenset()
    starts = [d for d in WEEKDAYS if d in days and (d - 1) % 7 not in days]
    first = starts[0] if starts else 0
    return day - timedelta(days=(day.weekday() - first) % 7)
