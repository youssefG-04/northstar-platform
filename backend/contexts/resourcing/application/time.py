"""Time entry and weekly timesheets (S1.6a; FR-TIM-01, FR-TIM-02).

- D-8: time is logged on a task for its assignee, by them or the project's manager; more than zero minutes, and at
  most 24 hours per person per day. The day's total is checked under a lock on the person's week, so two saves at
  once cannot both pass.
- N-3: entries change only while the week is open or was sent back. Submitting makes it read-only (the person may
  recall it until it is decided); approval locks it; reopening an approved week needs a reason and is audited.
- SOD-1: the week is decided on the approvals engine by someone holding `time:approve` over it, never its owner.

The week follows the work-week policy in force (Sunday to Thursday in Egypt), so it starts on the first working day.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Q, Sum

from contexts.approvals.application import engine as approvals
from contexts.commercial.application import agreements as commercial
from contexts.commercial.application import catalogue
from contexts.delivery.application import facts as delivery
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.people.application import calendar as people_calendar
from contexts.people.application import leave as people_leave
from contexts.people.application import profiles as people
from kernel import audit, clock
from kernel.problems import Problem

from ..domain.rules import (
    LoggingFacts,
    RuleError,
    check_day_total,
    check_minutes,
    check_reason,
    editable,
    elapsed_minutes,
    may_log,
    transition,
)
from ..infrastructure.models import RunningTimer, TimeEntry, Timesheet
from ..policies import TIME_APPROVE, TIME_ENTRY, TIME_READ

REQUEST_TYPE = "timesheet"
COST_CURRENCY = "EGP"  # standard costs are kept in EGP until multi-currency costing (S1.5a decision 5)


def latest_today() -> date:
    """Today somewhere on earth (UTC+14): a person's "today" is never refused as the future because their time zone
    is ahead of the server's."""
    return (clock.now() + timedelta(hours=14)).date()


def invalid(*pairs: tuple[str, str]) -> Problem:
    return Problem("validation.invalid", errors=[{"field": f, "code": c} for f, c in pairs])


def _locked(week: str) -> Problem:
    return Problem("state.invalid_transition", f"This week is {week}: its time can no longer be changed.",
                   extra={"rule": "N-3"})  # fmt: skip


# views -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DayView:
    date: date
    working: bool
    holiday: bool
    leave: str  # "", "full" or "half" (approved leave)
    minutes: int


@dataclass(frozen=True)
class CellView:
    date: date
    minutes: int
    note: str


@dataclass(frozen=True)
class LineView:
    task_id: uuid.UUID
    task_title: str
    task_status: str
    project_id: uuid.UUID | None
    project_name: str
    billable: bool
    can_bill: bool  # the project is billable
    minutes: int
    cells: list[CellView]


@dataclass(frozen=True)
class TaskOption:
    task_id: uuid.UUID
    task_title: str
    project_name: str
    can_bill: bool


@dataclass(frozen=True)
class TimesheetView:
    id: uuid.UUID | None  # None: nothing logged that week yet
    membership_id: uuid.UUID
    person_name: str
    week_start: date
    week_end: date
    status: str
    version: int  # 0 before the week exists
    submitted_at: datetime | None
    decided_at: datetime | None
    decided_by_name: str
    decision_comment: str
    reopen_reason: str
    days: list[DayView]
    lines: list[LineView]
    total_minutes: int
    billable_minutes: int
    capacity_minutes: int
    leave_minutes: int
    can_edit: bool
    can_submit: bool
    can_recall: bool
    can_reopen: bool
    can_decide: bool
    approval_id: uuid.UUID | None  # the pending approval request
    options: list[TaskOption]  # open tasks one may add as lines (own week only)


@dataclass(frozen=True)
class TimesheetRow:
    id: uuid.UUID
    membership_id: uuid.UUID
    person_name: str
    week_start: date
    status: str
    total_minutes: int
    billable_minutes: int
    submitted_at: datetime | None


def week_days(day: date, membership_id: uuid.UUID | None = None) -> list[people_calendar.WeekDay]:
    entity = people.legal_entity_of(membership_id) if membership_id else None
    return people_calendar.week_of(day, entity)


def _pending_request(sheet: Timesheet) -> uuid.UUID | None:
    if sheet.status != "submitted":
        return None
    found = next((r for r in approvals.history(REQUEST_TYPE, sheet.id) if r.status == "pending"), None)
    return found.id if found else None


def _can_decide(actor: Actor, sheet: Timesheet) -> bool:
    if sheet.status != "submitted" or sheet.membership_id == actor.membership_id:
        return False
    return Timesheet.objects.filter(scope_filter(actor, TIME_APPROVE, Timesheet), id=sheet.id).exists()


def _can_reopen(actor: Actor, sheet: Timesheet | None) -> bool:
    if sheet is None or sheet.status != "approved" or sheet.membership_id == actor.membership_id:
        return False
    return Timesheet.objects.filter(scope_filter(actor, TIME_APPROVE, Timesheet), id=sheet.id).exists()


def _view(
    actor: Actor, membership_id: uuid.UUID, day: date, sheet: Timesheet | None, *, only_task: uuid.UUID | None = None
) -> TimesheetView:
    """`only_task`: for someone who logs time on a person's task but may not read their week, that task alone, without
    the person's leave, capacity or review comments."""
    days = week_days(day, membership_id)
    start, end = days[0].date, days[-1].date
    entries = list(TimeEntry.objects.filter(timesheet=sheet).order_by("date")) if sheet else []
    if only_task:
        entries = [e for e in entries if e.task_id == only_task]
    tasks = delivery.task_facts({e.task_id for e in entries})
    by_task: dict[uuid.UUID, list[TimeEntry]] = defaultdict(list)
    for e in entries:
        by_task[e.task_id].append(e)
    lines = []
    for task_id, rows in by_task.items():
        t = tasks.get(task_id)
        lines.append(LineView(
            task_id, t.title if t else "", t.status if t else "", t.project_id if t else None,
            t.project_name if t else "", any(r.billable for r in rows), bool(t and t.project_billable),
            sum(r.minutes for r in rows), [CellView(r.date, r.minutes, r.note) for r in rows],
        ))  # fmt: skip
    lines.sort(key=lambda line: (line.project_name.casefold(), line.task_title.casefold()))
    per_day: dict[date, int] = defaultdict(int)
    for e in entries:
        per_day[e.date] += e.minutes
    leave: dict[date, str] = {}
    capacity = {"minutes": 0, "leave_minutes": 0}
    if not only_task:
        leave = people_leave.leave_days(membership_id, start, end)
        capacity = people.capacity_of(membership_id, start, end)
    comments = sheet if sheet and not only_task else None
    status = sheet.status if sheet else "open"
    mine = membership_id == actor.membership_id
    names = directory.members([membership_id, sheet.decided_by_id if sheet else None])
    options: list[TaskOption] = []
    if mine and editable(status):
        listed = set(by_task)
        options = [TaskOption(t.id, t.title, t.project_name, t.project_billable)
                   for t in delivery.open_tasks_of(membership_id) if t.id not in listed]  # fmt: skip
    return TimesheetView(
        id=sheet.id if sheet else None, membership_id=membership_id,
        person_name=names[membership_id].name if membership_id in names else "",
        week_start=start, week_end=end, status=status, version=sheet.version if sheet else 0,
        submitted_at=sheet.submitted_at if sheet else None, decided_at=sheet.decided_at if sheet else None,
        decided_by_name=names[sheet.decided_by_id].name if sheet and sheet.decided_by_id in names else "",
        decision_comment=comments.decision_comment if comments else "",
        reopen_reason=comments.reopen_reason if comments else "",
        days=[DayView(d.date, d.working, d.holiday, leave.get(d.date, ""), per_day.get(d.date, 0)) for d in days],
        lines=lines, total_minutes=sum(per_day.values()),
        billable_minutes=sum(e.minutes for e in entries if e.billable),
        capacity_minutes=capacity["minutes"], leave_minutes=capacity["leave_minutes"],
        can_edit=mine and editable(status), can_submit=mine and status in ("open", "rejected"),
        can_recall=mine and status == "submitted", can_reopen=_can_reopen(actor, sheet),
        can_decide=sheet is not None and _can_decide(actor, sheet),
        approval_id=_pending_request(sheet) if sheet else None, options=options,
    )  # fmt: skip


def _sheet(membership_id: uuid.UUID, week_start: date, *, lock: bool) -> Timesheet | None:
    rows = Timesheet.objects.filter(membership_id=membership_id, week_start=week_start)
    found: Timesheet | None = (rows.select_for_update() if lock else rows).first()
    return found


def _sheet_for_update(membership_id: uuid.UUID, week_start: date) -> Timesheet:
    """The person's week, created when first needed, locked for this transaction (serializes the D-8 day check)."""
    sheet = _sheet(membership_id, week_start, lock=True)
    if sheet is not None:
        return sheet
    try:
        with transaction.atomic():
            Timesheet(membership_id=membership_id, week_start=week_start).save(force_insert=True)
    except IntegrityError:
        pass  # created concurrently
    sheet = _sheet(membership_id, week_start, lock=True)
    assert sheet is not None
    return sheet


def _or_mine(scoped: Q, actor: Actor) -> Q:
    """A scope filter widened to one's own weeks. An empty Q means organization-wide (A) and stays as it is: OR-ing
    it with anything would narrow it."""
    return scoped | Q(membership_id=actor.membership_id) if scoped else scoped


def _readable(actor: Actor) -> Q:
    return _or_mine(scope_filter(actor, TIME_READ, Timesheet), actor)


# reading ------------------------------------------------------------------------------------------------------


def my_week(actor: Actor, day: date | None = None) -> TimesheetView:
    day = day or clock.now().date()
    start = week_days(day, actor.membership_id)[0].date
    return _view(actor, actor.membership_id, day, _sheet(actor.membership_id, start, lock=False))


def handed_in(week_start: date, membership_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """Who of these people submitted their timesheet for a week (it may be approved since)."""
    return set(
        Timesheet.objects.filter(
            week_start=week_start, membership_id__in=list(membership_ids), status__in=("submitted", "approved")
        ).values_list("membership_id", flat=True)
    )


def waiting(actor: Actor) -> int:
    """Submitted timesheets one can read that nobody has decided yet: their time cannot be billed until approved."""
    return Timesheet.objects.filter(_readable(actor), status="submitted").count()


def get_timesheet(actor: Actor, timesheet_id: uuid.UUID) -> TimesheetView:
    sheet = Timesheet.objects.filter(_readable(actor), id=timesheet_id).first()
    if sheet is None:
        raise Problem("not_found")
    return _view(actor, sheet.membership_id, sheet.week_start, sheet)


def list_timesheets(actor: Actor, *, status: str = "", week_start: date | None = None) -> list[TimesheetRow]:
    rows = Timesheet.objects.filter(_readable(actor))
    if status:
        rows = rows.filter(status=status)
    if week_start:
        rows = rows.filter(week_start=week_start)
    sheets = list(rows.order_by("-week_start", "membership_id")[:200])
    totals = {
        r["timesheet_id"]: r
        for r in TimeEntry.objects.filter(timesheet__in=sheets)
        .values("timesheet_id")
        .annotate(total=Sum("minutes"), billable=Sum("minutes", filter=Q(billable=True)))
    }
    names = directory.members(s.membership_id for s in sheets)
    return [
        TimesheetRow(
            s.id, s.membership_id, names[s.membership_id].name if s.membership_id in names else "", s.week_start,
            s.status, (totals.get(s.id) or {}).get("total") or 0, (totals.get(s.id) or {}).get("billable") or 0,
            s.submitted_at,
        )
        for s in sheets
    ]  # fmt: skip


@dataclass(frozen=True)
class PersonTime:
    membership_id: uuid.UUID
    name: str
    minutes: int


@dataclass(frozen=True)
class TaskTime:
    task_id: uuid.UUID
    minutes: int
    billable_minutes: int
    approved_minutes: int
    can_log: bool  # D-8: this reader may log time on the task now
    people: list[PersonTime]


def _can_log(actor: Actor, task_id: uuid.UUID) -> bool:
    if not actor.scopes(TIME_ENTRY):
        return False
    try:
        _task_for_logging(actor, task_id)
    except Problem:
        return False
    return True


def task_time(actor: Actor, task_id: uuid.UUID) -> TaskTime:
    """A task's actual hours (D-8: recomputed from its entries), for anyone who may see the task."""
    if task_id not in delivery.visible_tasks(actor, [task_id]):
        raise Problem("not_found")
    entries = list(TimeEntry.objects.filter(task_id=task_id).select_related("timesheet"))
    per_person: dict[uuid.UUID, int] = defaultdict(int)
    for e in entries:
        per_person[e.membership_id] += e.minutes
    names = directory.members(per_person)
    people_rows = [PersonTime(m, names[m].name if m in names else "", v) for m, v in per_person.items()]
    return TaskTime(
        task_id, sum(e.minutes for e in entries), sum(e.minutes for e in entries if e.billable),
        sum(e.minutes for e in entries if e.timesheet.status == "approved"), _can_log(actor, task_id),
        sorted(people_rows, key=lambda p: p.name.casefold()),
    )  # fmt: skip


# logging (D-8) --------------------------------------------------------------------------------------------------


def _rates(entry: TimeEntry, task: delivery.TaskFacts) -> None:
    """The rate snapshot: sell price of the task's job role on the client's or organization's rate card, in the
    agreement's currency (billable work only), and the role's standard cost."""
    entry.job_role_id = task.job_role_id
    entry.sell_currency, entry.sell_minor_per_hour, entry.cost_minor_per_hour = "", None, None
    if task.job_role_id is None:
        return
    entry.cost_minor_per_hour = catalogue.hourly_costs(COST_CURRENCY, entry.date).get(task.job_role_id)
    currency = commercial.currency_of(task.agreement_id) if task.agreement_id else None
    if entry.billable and currency:
        entry.sell_currency = currency
        entry.sell_minor_per_hour = catalogue.role_price_for(task.job_role_id, currency, task.company_id, entry.date)


def _not_assignee() -> Problem:
    return Problem("validation.invalid", "Time is logged by the task's assignee or the project's manager.",
                   errors=[{"field": "task_id", "code": "not_assignee"}], extra={"rule": "D-8"})  # fmt: skip


def _own_task(actor: Actor, task_id: uuid.UUID, day: date) -> tuple[delivery.TaskFacts, int | None]:
    """A task for one's own time, and the most minutes allowed when one may only correct what is already there."""
    task = delivery.task_facts([task_id]).get(task_id)
    if task and task.assignee_id == actor.membership_id and task.status in delivery.LOGGABLE:
        return task, None
    logged = (
        TimeEntry.objects.filter(membership_id=actor.membership_id, task_id=task_id, date=day)
        .values_list("minutes", flat=True)
        .first()
    )
    if task is not None and logged is not None:
        return task, logged
    _task_for_logging(actor, task_id)  # explains why not (404 when the task is not visible)
    raise _not_assignee()


def _task_for_logging(actor: Actor, task_id: uuid.UUID) -> delivery.TaskFacts:
    task = delivery.task_facts([task_id]).get(task_id)
    if task is None or task_id not in delivery.visible_tasks(actor, [task_id]):
        raise Problem("not_found")
    facts = LoggingFacts(
        task_has_assignee=task.assignee_id is not None,
        actor_is_assignee=task.assignee_id == actor.membership_id,
        actor_manages_project=task.project_manager_id == actor.membership_id,
    )
    if not facts.task_has_assignee:
        raise invalid(("task_id", "unassigned"))
    if not may_log(facts):
        raise _not_assignee()
    if task.status not in delivery.LOGGABLE:
        raise invalid(("task_id", "task_closed"))
    return task


def log_time(
    actor: Actor, *, task_id: uuid.UUID, day: date, minutes: int, billable: bool | None = None,
    note: str | None = None, add: bool = False, own: bool = False,
) -> TimesheetView:  # fmt: skip
    """Set the minutes of a task on a day (0 removes the entry), or add to them, for the task's assignee. `own` acts on
    the actor's own time only (the week grid, the timer), so a project manager never changes a colleague's by mistake.

    Once a task is reassigned or cancelled, whoever logged time on it may still lower or remove that time (a week sent
    back must stay correctable), but never add to it (D-8)."""
    try:
        check_minutes(minutes)
    except RuleError as exc:
        raise invalid(("minutes", str(exc))) from None
    task, ceiling = _own_task(actor, task_id, day) if own else (_task_for_logging(actor, task_id), None)
    if day > latest_today():
        raise invalid(("date", "future_date"))
    person = actor.membership_id if own else task.assignee_id
    assert person is not None
    start = week_days(day, person)[0].date
    with transaction.atomic():
        sheet = _sheet_for_update(person, start)
        if not editable(sheet.status):
            raise _locked(sheet.status)
        entry = TimeEntry.objects.filter(membership_id=person, task_id=task_id, date=day).first()
        if add:
            if minutes == 0:
                raise invalid(("minutes", "invalid_minutes"))
            minutes += entry.minutes if entry else 0
        if ceiling is not None and minutes > min(ceiling, entry.minutes if entry else 0):
            raise _not_assignee()
        others = (
            TimeEntry.objects.filter(membership_id=person, date=day)
            .exclude(task_id=task_id)
            .aggregate(t=Sum("minutes"))
        )["t"] or 0
        if minutes == 0:
            if entry is not None:
                removed = entry.id  # Django clears it on delete
                entry.delete()
                audit.record("resourcing.time.removed", "time_entry", removed,
                             {"task_id": str(task_id), "date": day.isoformat(), "minutes": entry.minutes},
                             actor_id=actor.identity_id)  # fmt: skip
        else:
            try:
                check_day_total(others, minutes)
            except RuleError as exc:
                errors = [{"field": "minutes", "code": str(exc)}]
                raise Problem("validation.invalid", "A day holds at most 24 hours of time.", errors=errors,
                              extra={"rule": "D-8"}) from None  # fmt: skip
            created = entry is None
            if entry is None:
                entry = TimeEntry(timesheet=sheet, membership_id=person, task_id=task_id, project_id=task.project_id,
                                  date=day, created_by_id=actor.membership_id,
                                  billable=task.project_billable)  # fmt: skip
            before = 0 if created else entry.minutes
            entry.minutes = minutes
            if billable is not None:
                entry.billable = billable and task.project_billable  # internal work is never billable
            if note is not None:
                entry.note = note.strip()[:500]
            entry.updated_at = clock.now()
            _rates(entry, task)
            entry.save()
            audit.record("resourcing.time.logged", "time_entry", entry.id,
                         {"task_id": str(task_id), "date": day.isoformat(), "minutes": minutes, "before": before,
                          "for": str(person)}, actor_id=actor.identity_id)  # fmt: skip
        sheet.version += 1
        sheet.save(update_fields=["version"])
    readable = person == actor.membership_id or Timesheet.objects.filter(_readable(actor), id=sheet.id).exists()
    return _view(actor, person, day, sheet, only_task=None if readable else task_id)


# the week's states (N-3) ---------------------------------------------------------------------------------------


def _summary(sheet: Timesheet) -> tuple[str, str]:
    name = directory.members([sheet.membership_id]).get(sheet.membership_id)
    total = TimeEntry.objects.filter(timesheet=sheet).aggregate(t=Sum("minutes"))["t"] or 0
    hours = f"{total // 60}:{total % 60:02d}"
    who = name.name if name else ""
    return (f"{who} · week of {sheet.week_start.isoformat()} · {hours} h",
            f"{who} · أسبوع {sheet.week_start.isoformat()} · {hours} س")  # fmt: skip


def _check_lock(sheet: Timesheet, lock: int | None) -> None:
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != sheet.version:
        raise Problem("conflict.version_mismatch")


def submit_week(actor: Actor, week_start: date, *, lock: int | None) -> TimesheetView:
    """Send one's own week for approval (an empty week may be submitted: it says no time was worked)."""
    start = week_days(week_start, actor.membership_id)[0].date
    with transaction.atomic():
        existing = _sheet(actor.membership_id, start, lock=True)
        if lock is None:
            raise Problem("conflict.precondition_required")
        if lock != (existing.version if existing else 0):
            raise Problem("conflict.version_mismatch")
        if start > latest_today():
            raise invalid(("week_start", "future_week"))
        sheet = existing or _sheet_for_update(actor.membership_id, start)
        try:
            sheet.status = transition(sheet.status, "submit")
        except RuleError:
            raise _locked(sheet.status) from None
        sheet.submitted_at, sheet.decided_at, sheet.decided_by_id = clock.now(), None, None
        sheet.version += 1
        sheet.save()
        summary, summary_ar = _summary(sheet)
        total = TimeEntry.objects.filter(timesheet=sheet).aggregate(t=Sum("minutes"))["t"] or 0
        hours = {"hours": round(total / 60, 2)}
        approvals.submit(REQUEST_TYPE, sheet.id, version=sheet.version, requester=sheet.membership_id,
                         summary=summary, summary_ar=summary_ar, attributes=hours)  # fmt: skip
        audit.record("resourcing.timesheet.submitted", "timesheet", sheet.id, {"minutes": total},
                     actor_id=actor.identity_id)  # fmt: skip
    return _view(actor, sheet.membership_id, sheet.week_start, sheet)


def recall(actor: Actor, timesheet_id: uuid.UUID, *, lock: int | None) -> TimesheetView:
    """Take one's submitted week back before it is decided."""
    with transaction.atomic():
        sheet = Timesheet.objects.select_for_update().filter(_readable(actor), id=timesheet_id).first()
        if sheet is None:
            raise Problem("not_found")
        if sheet.membership_id != actor.membership_id:
            raise Problem("state.invalid_transition", "Only the person whose week it is can recall it.")
        _check_lock(sheet, lock)
        try:
            sheet.status = transition(sheet.status, "recall")
        except RuleError:
            raise Problem("state.invalid_transition", "Only a week waiting for approval can be recalled.") from None
        sheet.submitted_at = None
        sheet.version += 1
        sheet.save()
        approvals.cancel(REQUEST_TYPE, sheet.id)
        audit.record("resourcing.timesheet.recalled", "timesheet", sheet.id, {}, actor_id=actor.identity_id)
    return _view(actor, sheet.membership_id, sheet.week_start, sheet)


def reopen(actor: Actor, timesheet_id: uuid.UUID, *, reason: str, lock: int | None) -> TimesheetView:
    """N-3: an approver reopens an approved week, with a reason that goes to the audit log."""
    try:
        cleaned = check_reason(reason)
    except RuleError as exc:
        raise invalid(("reason", str(exc))) from None
    with transaction.atomic():
        sheet = (
            Timesheet.objects.select_for_update()
            .filter(_or_mine(scope_filter(actor, TIME_APPROVE, Timesheet), actor), id=timesheet_id)
            .first()
        )  # fmt: skip
        if sheet is None:
            raise Problem("not_found")
        if sheet.membership_id == actor.membership_id:
            raise Problem("policy.sod_violation", "You cannot reopen your own week.", extra={"rule": "SOD-1"})
        if not Timesheet.objects.filter(scope_filter(actor, TIME_APPROVE, Timesheet), id=sheet.id).exists():
            raise Problem("not_found")
        _check_lock(sheet, lock)
        try:
            sheet.status = transition(sheet.status, "reopen")
        except RuleError:
            raise Problem("state.invalid_transition", "Only an approved week can be reopened.") from None
        if TimeEntry.objects.filter(timesheet=sheet, billed_ref__isnull=False).exists():
            raise invalid(("reason", "time_invoiced"))  # invoiced time keeps the hours the client was billed for
        sheet.reopen_reason, sheet.decided_at, sheet.decided_by_id, sheet.submitted_at = cleaned, None, None, None
        sheet.version += 1
        sheet.save()
        audit.record("resourcing.timesheet.reopened", "timesheet", sheet.id, {"reason": cleaned},
                     actor_id=actor.identity_id)  # fmt: skip
    return _view(actor, sheet.membership_id, sheet.week_start, sheet)


# the approvals engine ------------------------------------------------------------------------------------------


def timesheet_version(timesheet_id: uuid.UUID) -> int | None:
    return Timesheet.objects.filter(id=timesheet_id).values_list("version", flat=True).first()


def approver(actor: Actor, timesheet_id: uuid.UUID) -> bool:
    sheet = Timesheet.objects.filter(id=timesheet_id).first()
    return bool(sheet and _can_decide(actor, sheet))


def on_decided(actor: Actor, timesheet_id: uuid.UUID, decision: str, comment: str) -> None:
    sheet = Timesheet.objects.select_for_update().get(id=timesheet_id)
    sheet.status = transition(sheet.status, "approve" if decision == "approve" else "reject")
    sheet.decided_at, sheet.decided_by_id = clock.now(), actor.membership_id
    sheet.decision_comment = comment if decision != "approve" else ""
    sheet.version += 1
    sheet.save()
    audit.record(f"resourcing.timesheet.{sheet.status}", "timesheet", sheet.id, {"comment": comment},
                 actor_id=actor.identity_id)  # fmt: skip


# timer ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class TimerView:
    task_id: uuid.UUID
    task_title: str
    project_name: str
    started_at: datetime


def get_timer(actor: Actor) -> TimerView | None:
    timer = RunningTimer.objects.filter(membership_id=actor.membership_id).first()
    if timer is None:
        return None
    task = delivery.task_facts([timer.task_id]).get(timer.task_id)
    return TimerView(timer.task_id, task.title if task else "", task.project_name if task else "", timer.started_at)


def start_timer(actor: Actor, task_id: uuid.UUID, *, day: date | None = None) -> TimerView:
    """A timer runs for one's own task; starting another stops (and saves) the running one."""
    task = _task_for_logging(actor, task_id)
    if task.assignee_id != actor.membership_id:
        raise invalid(("task_id", "not_assignee"))
    with transaction.atomic():
        if RunningTimer.objects.filter(membership_id=actor.membership_id).exists():
            stop_timer(actor, day=day)
        RunningTimer(membership_id=actor.membership_id, task_id=task_id).save(force_insert=True)
    timer = get_timer(actor)
    assert timer is not None
    return timer


def stop_timer(actor: Actor, *, discard: bool = False, day: date | None = None) -> TimesheetView | None:
    """Add the elapsed minutes to today's entry for the task (D-8 still applies), or discard them. `day` is today where
    the person is: after midnight in Cairo it is still yesterday in UTC."""
    with transaction.atomic():
        timer = RunningTimer.objects.select_for_update().filter(membership_id=actor.membership_id).first()
        if timer is None:
            raise Problem("state.invalid_transition", "No timer is running.")
        started, task_id = timer.started_at, timer.task_id
        timer.delete()
        if discard:
            return None
        now = clock.now()
        return log_time(actor, task_id=task_id, day=day or now.date(), minutes=elapsed_minutes(started, now), add=True,
                        own=True)  # fmt: skip


def any_week_approved() -> bool:
    """The onboarding activation checklist (workflow 2.5): a first timesheet week approved."""
    return Timesheet.objects.filter(status="approved").exists()
