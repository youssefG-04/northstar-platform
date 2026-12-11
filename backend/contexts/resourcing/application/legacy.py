"""Time from the legacy platform (FR-MIG-01; ADR-0051), loaded as it was into a new organization: each person's weeks
and the minutes they logged on tasks.

The legacy platform had no timesheet approval: every imported week is approved, by nobody, with the reason on it, so
its time is locked as history (N-3). Legacy tasks had no job role, so imported time carries no cost or sell rate, as
for any task without one. Northstar keeps one entry per person, task and day (D-8): legacy records of the same day are
added together while they fit in a day, and the ones that do not fit, or whose task was not imported, are kept aside.
The importer (contexts.migration) calls it inside the organization's tenant context, after delivery, and audits the
import.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date

from django.db.models import Sum

from kernel import clock

from ..domain.rules import MAX_DAY_MINUTES
from ..infrastructure.models import TimeEntry, Timesheet

SHEETS, ENTRIES = "resourcing.timesheets", "resourcing.time_entries"


@dataclass(frozen=True)
class SheetIn:
    id: uuid.UUID
    membership_id: uuid.UUID
    week_start: date
    comment: str


@dataclass(frozen=True)
class EntryIn:
    id: uuid.UUID
    timesheet_id: uuid.UUID
    membership_id: uuid.UUID
    task_id: uuid.UUID | None
    date: date
    minutes: int
    billable: bool
    note: str


@dataclass(frozen=True)
class Aside:
    entity: str
    id: uuid.UUID
    reason: str


@dataclass
class Loaded:
    counts: dict[str, int] = field(default_factory=dict)
    aside: list[Aside] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    merged: dict[uuid.UUID, uuid.UUID] = field(default_factory=dict)  # legacy record -> the entry it was added to


def load(
    sheets: Iterable[SheetIn], entries: Iterable[EntryIn], *, by: uuid.UUID,
    tasks: Mapping[uuid.UUID, uuid.UUID | None], billable: set[uuid.UUID],
) -> Loaded:  # fmt: skip
    """`tasks`: the imported tasks and their projects; `billable`: the imported projects that are billable."""
    out = Loaded()
    now = clock.now()
    loaded: set[uuid.UUID] = set()
    weeks: set[tuple[uuid.UUID, date]] = set()
    approved: list[Timesheet] = []
    for s in sheets:
        if (s.membership_id, s.week_start) in weeks:
            out.aside.append(Aside(SHEETS, s.id, "a second week for the same person"))
            continue
        loaded.add(s.id)
        weeks.add((s.membership_id, s.week_start))
        approved.append(Timesheet(id=s.id, membership_id=s.membership_id, week_start=s.week_start, status="approved",
                                  decided_at=now, decision_comment=s.comment[:2000], created_at=now))  # fmt: skip
    Timesheet.objects.bulk_create(approved, batch_size=1000)
    rows: dict[tuple[uuid.UUID, uuid.UUID, date], TimeEntry] = {}
    unbilled = 0
    for e in sorted(entries, key=lambda e: (e.date, str(e.id))):
        if e.timesheet_id not in loaded:
            out.aside.append(Aside(ENTRIES, e.id, "its week was not imported"))
            continue
        if e.task_id is None or e.task_id not in tasks:
            out.aside.append(Aside(ENTRIES, e.id, "its task was not imported"))
            continue
        if not 0 < e.minutes <= MAX_DAY_MINUTES:
            out.aside.append(Aside(ENTRIES, e.id, f"{e.minutes} minutes in a day"))
            continue
        project = tasks[e.task_id]
        key = (e.membership_id, e.task_id, e.date)
        same = rows.get(key)
        if same is not None:
            if same.minutes + e.minutes > MAX_DAY_MINUTES:
                out.aside.append(Aside(ENTRIES, e.id, "with the same day's other time on the task, more than a day"))
                continue
            same.minutes += e.minutes
            same.note = "; ".join(n for n in (same.note, e.note) if n)[:500]
            out.merged[e.id] = same.id
            continue
        unbilled += e.billable and project not in billable
        rows[key] = TimeEntry(
            id=e.id, timesheet_id=e.timesheet_id, membership_id=e.membership_id, task_id=e.task_id, project_id=project,
            date=e.date, minutes=e.minutes, billable=e.billable and project in billable, note=e.note[:500],
            created_by_id=by, created_at=now, updated_at=now,
        )  # fmt: skip
    TimeEntry.objects.bulk_create(rows.values(), batch_size=1000)
    out.counts = {"timesheets": len(loaded), "time_entries": len(rows)}
    if out.merged:
        out.notes.append(f"{len(out.merged)} legacy time records were added to the same person's time on the same "
                         "task and day")  # fmt: skip
    if unbilled:
        out.notes.append(f"{unbilled} time records marked billable are on projects imported as not billable: "
                         "imported as not billable")  # fmt: skip
    return out


def present(ids: Mapping[str, Iterable[uuid.UUID]]) -> dict[str, int]:
    """For the post-load reconciliation: how many of these legacy records are in Northstar, by interchange entity."""
    models = {SHEETS: Timesheet, ENTRIES: TimeEntry}
    return {e: models[e].objects.filter(id__in=list(wanted)).count() for e, wanted in ids.items() if e in models}


def minutes_logged() -> int:
    return int(TimeEntry.objects.aggregate(total=Sum("minutes"))["total"] or 0)
