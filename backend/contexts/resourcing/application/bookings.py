"""Bookings and the resource schedule (S1.6b; FR-RES-02, SCREEN_SPECIFICATIONS S-40).

- N-11: confirmed and tentative work are counted apart everywhere; no total adds them together. Work on a deal is
  tentative until it is moved to the project the deal became.
- N-12: capacity is net of approved leave. Work that only fits by using someone's leave needs a reason.
- Who may book whom: everyone (A), the people of one's units (T, D), or a project's manager the people on that
  project's team (P), through the same scope rules that decide what one sees.

Past weeks are history: their bookings no longer change.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import transaction
from django.db.models import Q, Sum

from contexts.commercial.application import catalogue
from contexts.crm.application import opportunities as crm
from contexts.delivery.application import facts as delivery
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.org.application import queries as org
from contexts.people.application import calendar as people_calendar
from contexts.people.application import schedule as people_schedule
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain import bookings as rules
from ..infrastructure.models import Booking
from ..policies import SCHEDULE_MANAGE, SCHEDULE_READ

MAX_SHOWN_WEEKS = 26
Week = tuple[date, date]


def _invalid(exc: rules.BookingError) -> Problem:
    rule = {"on_leave": "N-12", "deal_is_tentative": "N-11"}.get(str(exc))
    extra = {"extra": {"rule": rule}} if rule else {}
    return Problem("validation.invalid", errors=[{"field": exc.field, "code": str(exc)}], **extra)  # type: ignore[arg-type]


def _refuse(field: str, code: str) -> Problem:
    return _invalid(rules.BookingError(field, code))


def week_start(day: date) -> date:
    return people_calendar.week_of(day)[0].date


def shown_weeks(day: date, count: int) -> list[Week]:
    start = week_start(day)
    return [(start + timedelta(days=7 * i), start + timedelta(days=7 * i + 6)) for i in range(count)]


# views -------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RoleRef:
    id: uuid.UUID
    name_en: str
    name_ar: str


@dataclass(frozen=True)
class BookingView:
    id: uuid.UUID
    membership_id: uuid.UUID | None
    person_name: str
    job_role: RoleRef | None
    project_id: uuid.UUID | None
    opportunity_id: uuid.UUID | None
    work_name: str  # the project's or deal's name; empty for a deal the reader may not see
    confidence: str
    week_start: date
    minutes: int
    note: str
    override_reason: str
    version: int
    can_edit: bool


@dataclass(frozen=True)
class CellView:
    week_start: date
    capacity_minutes: int
    leave_minutes: int
    holidays: int
    confirmed_minutes: int
    tentative_minutes: int  # N-11: never part of confirmed_minutes
    utilization: int | None  # confirmed work, in percent of capacity
    over: bool


@dataclass(frozen=True)
class PersonRow:
    membership_id: uuid.UUID
    name: str
    unit: org.UnitRef | None
    cells: list[CellView]


@dataclass(frozen=True)
class DemandView:
    week_start: date
    confirmed_minutes: int
    tentative_minutes: int


@dataclass(frozen=True)
class RoleRow:
    """Work planned for a role nobody fills yet (it uses nobody's capacity)."""

    job_role: RoleRef
    cells: list[DemandView]


@dataclass(frozen=True)
class CapacityView:
    weeks: list[Week]
    people: list[PersonRow]
    roles: list[RoleRow]
    totals: list[CellView]  # the people's weeks together, without unfilled roles
    over_allocated: int  # people with at least one week over capacity
    can_manage: bool


def _roles() -> dict[uuid.UUID, RoleRef]:
    return {r.id: RoleRef(r.id, r.name_en, r.name_ar) for r in catalogue.list_job_roles()}


def _past(start: date) -> bool:
    """The week is over everywhere on earth."""
    return start + timedelta(days=6) < (clock.now() - timedelta(hours=12)).date()


def _views(actor: Actor, rows: Iterable[Booking]) -> list[BookingView]:
    rows = list(rows)
    names = directory.members(b.membership_id for b in rows)
    roles = _roles() if any(b.job_role_id for b in rows) else {}
    projects = delivery.project_refs(b.project_id for b in rows if b.project_id)
    deals = crm.deal_refs(actor, {b.opportunity_id for b in rows if b.opportunity_id})
    manageable = set(
        Booking.objects.filter(scope_filter(actor, SCHEDULE_MANAGE, Booking), id__in=[b.id for b in rows])
        .values_list("id", flat=True)
    )  # fmt: skip
    out = []
    for b in rows:
        work: Any = projects.get(b.project_id) if b.project_id else deals.get(b.opportunity_id or b.id)
        out.append(BookingView(
            b.id, b.membership_id, names[b.membership_id].name if b.membership_id in names else "",
            roles.get(b.job_role_id) if b.job_role_id else None, b.project_id, b.opportunity_id,
            work.name if work else "", b.confidence, b.week_start, b.minutes, b.note, b.override_reason, b.version,
            b.id in manageable and not _past(b.week_start),
        ))  # fmt: skip
    return out


# reading -----------------------------------------------------------------------------------------------------------


def _reach(actor: Actor, permission: str) -> set[uuid.UUID]:
    """The people whose weeks one may see, or book."""
    workers = directory.active_workers()
    scopes = actor.scopes(permission)
    if "A" in scopes:
        return workers
    found: set[uuid.UUID] = set()
    for scope in scopes & {"T", "D"}:
        found |= org.members_of(org.coverage(actor, scope).unit_ids)
    if "P" in scopes:
        found |= delivery.team_of(delivery.managed_projects(actor.membership_id))
    if "C" in scopes:
        found |= delivery.team_of(delivery.client_projects(actor.membership_id))
    if "O" in scopes:
        found.add(actor.membership_id)
    return found & workers


def _check_range(weeks: int) -> None:
    if not 1 <= weeks <= MAX_SHOWN_WEEKS:
        raise _refuse("weeks", "too_many_weeks")


def _cell(
    start: date, confirmed: int, tentative: int, capacity: int = 0, leave: int = 0, holidays: int = 0
) -> CellView:
    return CellView(start, capacity, leave, holidays, confirmed, tentative, rules.utilization(confirmed, capacity),
                    rules.over(confirmed, capacity))  # fmt: skip


def capacity(actor: Actor, day: date | None = None, weeks: int = 8) -> CapacityView:
    """Each person's weeks: capacity after leave, confirmed and tentative work. A person's totals include work on
    projects the reader does not see, as minutes only."""
    _check_range(weeks)
    shown = shown_weeks(day or clock.now().date(), weeks)
    first, last = shown[0][0], shown[-1][1]
    # Also whoever still has bookings one may see, so the work of someone who left can be given to others.
    visible = Booking.objects.filter(scope_filter(actor, SCHEDULE_READ, Booking), week_start__range=(first, last))
    planned = set(visible.filter(membership__isnull=False).values_list("membership_id", flat=True))
    people = _reach(actor, SCHEDULE_READ) | planned | {actor.membership_id}
    booked: dict[tuple[Any, int, str], int] = defaultdict(int)
    for membership, start, confidence, minutes in Booking.objects.filter(
        membership_id__in=people, week_start__range=(first, last)
    ).values_list("membership_id", "week_start", "confidence", "minutes"):
        booked[membership, (start - first).days // 7, confidence] += minutes
    unfilled = visible.filter(membership__isnull=True).values_list("job_role_id", "week_start", "confidence", "minutes")
    wanted: set[uuid.UUID] = set()
    for role, start, confidence, minutes in unfilled:
        booked[role, (start - first).days // 7, confidence] += minutes
        wanted.add(role)

    figures = people_schedule.weekly_capacity(people, shown)
    names = directory.members(people)
    homes = org.home_units(people)
    units = org.unit_refs(homes.values())
    rows = []
    for m in people:
        cells = [
            _cell(start, booked[m, i, "confirmed"], booked[m, i, "tentative"], figures[m][i].minutes,
                  figures[m][i].leave_minutes, figures[m][i].holidays)
            for i, (start, _) in enumerate(shown)
        ]  # fmt: skip
        home = homes.get(m)
        rows.append(PersonRow(m, names[m].name if m in names else "", units.get(home) if home else None, cells))
    rows.sort(key=lambda r: (r.unit is None, r.unit.name_en.casefold() if r.unit else "", r.name.casefold()))
    roles = _roles() if wanted else {}
    role_rows = [
        RoleRow(roles[r], [DemandView(start, booked[r, i, "confirmed"], booked[r, i, "tentative"])
                           for i, (start, _) in enumerate(shown)])
        for r in wanted if r in roles
    ]  # fmt: skip
    role_rows.sort(key=lambda r: r.job_role.name_en.casefold())
    totals = [
        _cell(start, sum(r.cells[i].confirmed_minutes for r in rows), sum(r.cells[i].tentative_minutes for r in rows),
              sum(r.cells[i].capacity_minutes for r in rows), sum(r.cells[i].leave_minutes for r in rows))
        for i, (start, _) in enumerate(shown)
    ]  # fmt: skip
    return CapacityView(shown, rows, role_rows, totals, sum(1 for r in rows if any(c.over for c in r.cells)),
                        bool(actor.scopes(SCHEDULE_MANAGE)))  # fmt: skip


def get_booking(actor: Actor, booking_id: uuid.UUID) -> BookingView:
    """One booking one may see (as `list_bookings`)."""
    scoped = scope_filter(actor, SCHEDULE_READ, Booking)
    if scoped:
        scoped |= Q(membership_id=actor.membership_id)
    found = list(Booking.objects.filter(scoped, id=booking_id))
    if not found:
        raise Problem("not_found")
    return _views(actor, found)[0]


def list_bookings(actor: Actor, day: date | None = None, weeks: int = 8) -> list[BookingView]:
    _check_range(weeks)
    shown = shown_weeks(day or clock.now().date(), weeks)
    scoped = scope_filter(actor, SCHEDULE_READ, Booking)
    if scoped:  # an empty Q is organization-wide (A)
        scoped |= Q(membership_id=actor.membership_id)
    rows = Booking.objects.filter(scoped, week_start__range=(shown[0][0], shown[-1][1]))
    return _views(actor, rows.order_by("week_start", "confidence", "created_at"))


@dataclass(frozen=True)
class Choice:
    id: uuid.UUID
    name: str


@dataclass(frozen=True)
class OptionsView:
    people: list[Choice]
    roles: list[RoleRef]
    projects: list[Choice]
    deals: list[Choice]


def _own_projects_only(actor: Actor) -> bool:
    return not actor.scopes(SCHEDULE_MANAGE) & {"A", "T", "D"}


def options(actor: Actor) -> OptionsView:
    """What one may choose when booking."""
    people = _reach(actor, SCHEDULE_MANAGE)
    names = directory.members(people)
    own = _own_projects_only(actor)
    return OptionsView(
        sorted((Choice(m, names[m].name) for m in people if m in names), key=lambda c: c.name.casefold()),
        [RoleRef(r.id, r.name_en, r.name_ar) for r in catalogue.list_job_roles() if not r.archived],
        [Choice(p.id, p.name) for p in delivery.open_projects(actor, managed_only=own)],
        [] if own else [Choice(d.id, d.name) for d in crm.deal_refs(actor).values()],
    )


# planning ----------------------------------------------------------------------------------------------------------


def _check_work(actor: Actor, b: Booking) -> None:
    if b.project_id:
        allowed = {p.id for p in delivery.open_projects(actor, managed_only=_own_projects_only(actor))}
        if b.project_id not in allowed:
            raise _refuse("project_id", "not_bookable")
    elif b.opportunity_id:
        deal = crm.deal_refs(actor, [b.opportunity_id]).get(b.opportunity_id)
        if deal is None or deal.outcome == "lost" or _own_projects_only(actor):
            raise _refuse("opportunity_id", "not_bookable")


def _check_who(actor: Actor, b: Booking) -> None:
    if b.job_role_id:
        role = next((r for r in catalogue.list_job_roles() if r.id == b.job_role_id), None)
        if role is None or role.archived:
            raise _refuse("job_role_id", "not_bookable")
        return
    assert b.membership_id is not None
    scopes = actor.scopes(SCHEDULE_MANAGE)
    if b.membership_id not in _reach(actor, SCHEDULE_MANAGE):
        raise _refuse("membership_id", "not_bookable")
    if "A" in scopes:
        return
    led = {m for s in scopes & {"T", "D"} for m in org.members_of(org.coverage(actor, s).unit_ids)}
    if b.membership_id in led:
        return
    project = delivery.project_refs([b.project_id]).get(b.project_id) if b.project_id else None
    if (
        project is None
        or project.manager_id != actor.membership_id
        or b.membership_id not in delivery.team_of([project.id])
    ):
        raise _refuse("membership_id", "not_on_team")


def _check_leave(b: Booking) -> None:
    """N-12, per confidence: tentative work is weighed against other tentative work only (N-11)."""
    if b.membership_id is None:
        return
    end = b.week_start + timedelta(days=6)
    week = people_schedule.weekly_capacity([b.membership_id], [(b.week_start, end)])[b.membership_id][0]
    others = Booking.objects.filter(membership_id=b.membership_id, confidence=b.confidence,
                                    week_start__range=(b.week_start, end)).exclude(id=b.id)  # fmt: skip
    booked = (others.aggregate(t=Sum("minutes"))["t"] or 0) + b.minutes
    rules.check_leave(booked, week.minutes, week.leave_minutes, b.override_reason)


FIELDS = ("membership_id", "job_role_id", "project_id", "opportunity_id", "confidence", "minutes", "note",
          "override_reason")  # fmt: skip


def _check(actor: Actor, b: Booking, *, who: bool = True, work: bool = True) -> None:
    try:
        rules.check_plan(rules.Plan(b.membership_id, b.job_role_id, b.project_id, b.opportunity_id, b.confidence,
                                    b.minutes))  # fmt: skip
        if _past(b.week_start):
            raise rules.BookingError("week_start", "past_week")
        if work:
            _check_work(actor, b)
        if who:
            _check_who(actor, b)
        _check_leave(b)
    except rules.BookingError as exc:
        raise _invalid(exc) from None


def _record(actor: Actor, action: str, b: Booking, booking_id: uuid.UUID | None = None) -> None:
    audit.record(f"resourcing.booking.{action}", "booking", booking_id or b.id, {
        "for": str(b.membership_id or b.job_role_id), "work": str(b.project_id or b.opportunity_id),
        "confidence": b.confidence, "week": b.week_start.isoformat(), "minutes": b.minutes,
        **({"override_reason": b.override_reason} if b.override_reason else {}),
    }, actor_id=actor.identity_id)  # fmt: skip


def create(actor: Actor, data: Mapping[str, Any], *, day: date, weeks: int = 1) -> list[BookingView]:
    """The same minutes in each of `weeks` weeks, from the week holding `day`."""
    try:
        rules.check_weeks(weeks)
    except rules.BookingError as exc:
        raise _invalid(exc) from None
    rows = []
    with transaction.atomic():
        for i, (start, _) in enumerate(shown_weeks(day, weeks)):
            b = Booking(week_start=start, created_by_id=actor.membership_id,
                        **{f: data[f] for f in FIELDS if f in data})  # fmt: skip
            _check(actor, b, who=i == 0, work=i == 0)
            b.save(force_insert=True)
            _record(actor, "created", b)
            rows.append(b)
    return _views(actor, rows)


def _locked(actor: Actor, booking_id: uuid.UUID, lock: int | None) -> Booking:
    b: Booking | None = (
        Booking.objects.select_for_update()
        .filter(scope_filter(actor, SCHEDULE_MANAGE, Booking), id=booking_id)
        .first()
    )  # fmt: skip
    if b is None:
        raise Problem("not_found")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != b.version:
        raise Problem("conflict.version_mismatch", extra={"current_version": b.version})
    if _past(b.week_start):
        raise Problem("state.invalid_transition", "Bookings in past weeks no longer change.")
    return b


def update(actor: Actor, booking_id: uuid.UUID, changes: Mapping[str, Any], *, lock: int | None) -> BookingView:
    """Change or move a booking: another person, week, work or number of minutes."""
    with transaction.atomic():
        b = _locked(actor, booking_id, lock)
        before = {f: getattr(b, f) for f in FIELDS}
        for f in FIELDS:
            if f in changes:
                setattr(b, f, changes[f])
        if changes.get("week_start"):
            b.week_start = week_start(changes["week_start"])
        who = (b.membership_id, b.job_role_id) != (before["membership_id"], before["job_role_id"])
        work = (b.project_id, b.opportunity_id) != (before["project_id"], before["opportunity_id"])
        _check(actor, b, who=who or work, work=work)
        b.version += 1
        b.updated_at = clock.now()
        b.save()
        _record(actor, "changed", b)
    return _views(actor, [b])[0]


def split(
    actor: Actor, booking_id: uuid.UUID, *, minutes: int, changes: Mapping[str, Any], lock: int | None
) -> list[BookingView]:
    """Move part of a booking to another person, role or week; the rest stays."""
    with transaction.atomic():
        b = _locked(actor, booking_id, lock)
        if not 0 < minutes < b.minutes:
            raise _refuse("minutes", "invalid_split")
        b.minutes -= minutes
        b.version += 1
        b.updated_at = clock.now()
        b.save()
        part = Booking(created_by_id=actor.membership_id, week_start=b.week_start, minutes=minutes,
                       **{f: getattr(b, f) for f in FIELDS if f not in ("minutes", "override_reason")})  # fmt: skip
        for f in ("membership_id", "job_role_id", "override_reason"):
            if f in changes:
                setattr(part, f, changes[f])
        if changes.get("week_start"):
            part.week_start = week_start(changes["week_start"])
        _check(actor, part, work=False)
        part.save(force_insert=True)
        _record(actor, "changed", b)
        _record(actor, "created", part)
    return _views(actor, [b, part])


def remove(actor: Actor, booking_id: uuid.UUID, *, lock: int | None) -> None:
    with transaction.atomic():
        b = _locked(actor, booking_id, lock)
        b.delete()
        _record(actor, "removed", b, booking_id)  # Django clears the id on delete


def confirm_deal(
    actor: Actor, opportunity_id: uuid.UUID, project_id: uuid.UUID, override_reason: str = ""
) -> list[BookingView]:
    """The deal became a project: its tentative bookings (from this week on) become confirmed work there (N-11)."""
    with transaction.atomic():
        rows = [
            b
            for b in Booking.objects.select_for_update()
            .filter(scope_filter(actor, SCHEDULE_MANAGE, Booking), opportunity_id=opportunity_id)
            .order_by("week_start")
            if not _past(b.week_start)
        ]
        if not rows:
            raise Problem("not_found")
        deal = crm.deal_refs(actor, [opportunity_id]).get(opportunity_id)
        project = delivery.project_refs([project_id]).get(project_id)
        if deal is None or deal.outcome != "won":
            raise _refuse("opportunity_id", "deal_not_won")
        if project is None or project.company_id != deal.company_id:
            raise _refuse("project_id", "other_client")
        for i, b in enumerate(rows):
            b.opportunity_id, b.project_id, b.confidence = None, project_id, "confirmed"
            b.override_reason = b.override_reason or override_reason
            _check(actor, b, who=False, work=i == 0)
            b.version += 1
            b.updated_at = clock.now()
            b.save()
            _record(actor, "confirmed", b)
    return _views(actor, rows)


# events ------------------------------------------------------------------------------------------------------------


def report_conflicts(membership_id: uuid.UUID, start: date, end: date) -> None:
    """Tell the managers of a person's confirmed work in weeks that approved leave has overbooked. The message names
    the week, never the leave (N-12)."""
    first = week_start(start)
    weeks = [w for w in shown_weeks(first, (end - first).days // 7 + 1) if not _past(w[0])]
    if not weeks:
        return
    figures = people_schedule.weekly_capacity([membership_id], weeks)[membership_id]
    for (monday, sunday), week in zip(weeks, figures, strict=True):
        booked = list(Booking.objects.filter(membership_id=membership_id, confidence="confirmed",
                                             week_start__range=(monday, sunday)))  # fmt: skip
        if not rules.over(sum(b.minutes for b in booked), week.minutes):
            continue
        projects = delivery.project_refs(b.project_id for b in booked if b.project_id)
        managers = {str(p.manager_id) for p in projects.values() if p.manager_id != membership_id}
        name = directory.members([membership_id]).get(membership_id)
        if managers:
            outbox.emit("resourcing.overbooked", {"managers": sorted(managers), "name": name.name if name else "",
                                                  "week": monday.isoformat()})  # fmt: skip


def release(*, project_id: uuid.UUID | None = None, opportunity_id: uuid.UUID | None = None) -> int:
    """Drop the bookings of work that will not happen, from next week on (this week's stay as planned)."""
    next_week = week_start(clock.now().date()) + timedelta(days=7)
    work = Q(project_id=project_id) if project_id else Q(opportunity_id=opportunity_id, opportunity_id__isnull=False)
    rows = Booking.objects.filter(work, week_start__gte=next_week)
    removed = 0
    for b in list(rows):
        booking_id = b.id
        b.delete()
        audit.record("resourcing.booking.released", "booking", booking_id,
                     {"work": str(project_id or opportunity_id), "week": b.week_start.isoformat(),
                      "minutes": b.minutes})  # fmt: skip
        removed += 1
    return removed
