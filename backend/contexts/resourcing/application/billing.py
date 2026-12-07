"""Approved time, for invoicing (S1.7): what can be billed, and marking it as billed."""

import uuid
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date

from django.db.models import Q

from ..infrastructure.models import TimeEntry, Timesheet


@dataclass(frozen=True)
class BillableTime:
    id: uuid.UUID
    project_id: uuid.UUID
    date: date
    minutes: int
    job_role_id: uuid.UUID | None
    currency: str
    rate_minor: int | None  # per hour, in `currency`


def _rows(where: Q, through: date) -> list[BillableTime]:
    rows = TimeEntry.objects.filter(where, billable=True, date__lte=through).order_by("date", "id")
    return [BillableTime(e.id, e.project_id, e.date, e.minutes, e.job_role_id, e.sell_currency, e.sell_minor_per_hour)
            for e in rows if e.project_id]  # fmt: skip


def approved_time(project_ids: Iterable[uuid.UUID], through: date) -> list[BillableTime]:
    """Approved billable time not billed yet, at the rates kept with it."""
    return _rows(Q(project_id__in=set(project_ids), billed_ref__isnull=True, timesheet__status="approved"), through)


def worked_time(project_ids: Iterable[uuid.UUID], through: date) -> list[BillableTime]:
    """All approved billable time, billed or not: what a retainer's allowance was used for."""
    return _rows(Q(project_id__in=set(project_ids), timesheet__status="approved"), through)


def waiting_time(project_ids: Iterable[uuid.UUID], through: date) -> list[BillableTime]:
    """Billable time nobody has approved yet."""
    return _rows(Q(project_id__in=set(project_ids)) & ~Q(timesheet__status="approved"), through)


def mark_billed(entry_ids: Collection[uuid.UUID], ref: uuid.UUID) -> bool:
    """False when some of it was billed, reopened or changed meanwhile (the weeks are locked against reopening)."""
    sheets = TimeEntry.objects.filter(id__in=entry_ids).values("timesheet_id")
    list(Timesheet.objects.select_for_update().filter(id__in=sheets).order_by("id").values_list("id", flat=True))
    rows = TimeEntry.objects.filter(id__in=entry_ids, billed_ref__isnull=True, timesheet__status="approved")
    return rows.update(billed_ref=ref) == len(entry_ids)


def release(refs: Iterable[uuid.UUID]) -> None:
    TimeEntry.objects.filter(billed_ref__in=set(refs)).update(billed_ref=None)
