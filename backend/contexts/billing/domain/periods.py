"""Retainer periods: months counted from the agreement's start (15 Jan - 14 Feb, 15 Feb - 14 Mar ...). The last period
of an agreement that ends inside it is charged by its days."""

import calendar
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .lines import QUANTITY_STEP


def add_months(day: date, months: int) -> date:
    """The same day months later, or the month's last day when it has no such day (31 Jan -> 28 Feb)."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


@dataclass(frozen=True)
class Period:
    start: date
    end: date  # inclusive
    portion: Decimal  # 1 for a whole month


def periods(start: date, end: date | None, through: date) -> Iterator[Period]:
    """The periods that began on or before `through`."""
    n = 0
    while (first := add_months(start, n)) <= through and (end is None or first <= end):
        n += 1
        last = add_months(start, n) - timedelta(days=1)
        portion = Decimal(1)
        if end is not None and end < last:
            portion = Decimal((end - first).days + 1) / Decimal((last - first).days + 1)
            last = end
        yield Period(first, last, portion.quantize(QUANTITY_STEP, rounding=ROUND_HALF_UP))
