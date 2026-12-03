"""Leave rules (S1.2; A-7, N-14): counting the working days a request covers, split by year, and the yearly
entitlement from tiers by years of service and age. Units are days; half-days at either end count 0.5."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

HALF = Decimal("0.5")
MAX_REQUEST_DAYS = 400


class LeaveError(ValueError):
    """The message is the error code."""


def counted_days(
    start: date, end: date, *, is_working_day: Callable[[date], bool], start_half: bool = False,
    end_half: bool = False,
) -> dict[int, Decimal]:  # fmt: skip
    """Working days per calendar year (N-14: a request across New Year posts usage to each year). A half day at
    either end counts 0.5; a one-day request cannot be half twice. Non-working days count nothing."""
    if end < start:
        raise LeaveError("ends_before_start")
    if (end - start).days > MAX_REQUEST_DAYS:
        raise LeaveError("range_too_long")
    if start == end and start_half and end_half:
        raise LeaveError("invalid_half_days")
    per_year: dict[int, Decimal] = {}
    day = start
    while day <= end:
        if is_working_day(day):
            amount = Decimal(1)
            if (day == start and start_half) or (day == end and end_half):
                amount = HALF
            per_year[day.year] = per_year.get(day.year, Decimal(0)) + amount
        day += timedelta(days=1)
    if not per_year:
        raise LeaveError("no_working_days")
    return per_year


def total(per_year: Mapping[int, Decimal]) -> Decimal:
    return sum(per_year.values(), Decimal(0))


@dataclass(frozen=True)
class Tier:
    """From `years` of completed service (or `age`), this many days a year."""

    days: Decimal
    years: int = 0
    age: int | None = None


def entitlement(tiers: Sequence[Tier], *, service_years: int, age: int | None) -> Decimal:
    """The largest entitlement whose service or age threshold is met (Egypt: 15 days in the first year, 21 from the
    second, 30 after 10 years or from age 50; verified by the organization's legal adviser)."""
    best = Decimal(0)
    for tier in tiers:
        by_service = service_years >= tier.years and tier.age is None
        by_age = tier.age is not None and age is not None and age >= tier.age
        if (by_service or by_age) and tier.days > best:
            best = tier.days
    return best


def completed_years(since: date | None, on: date) -> int:
    if since is None or since > on:
        return 0
    years = on.year - since.year - ((on.month, on.day) < (since.month, since.day))
    return max(0, years)


def prorate(days: Decimal, start: date | None, year: int) -> Decimal:
    """A first partial year earns its share of the year in whole months, rounded to half days."""
    if start is None or start.year < year:
        return days
    if start.year > year:
        return Decimal(0)
    months = 12 - start.month + 1
    return (days * months / 12 / HALF).quantize(Decimal(1), rounding=ROUND_HALF_UP) * HALF


def overlaps(start: date, end: date, others: Sequence[tuple[date, date]]) -> bool:
    return any(start <= o_end and o_start <= end for o_start, o_end in others)
