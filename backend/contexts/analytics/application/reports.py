"""Profitability, burn and utilization, from the read models only (FR-ANA-01..03, ADR-0017).

Every figure is known or unavailable with its reasons (L-15, N-17). Cost and margin are left out for readers without
the `COST` class (the interface shows them as restricted); revenue and hours stay.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

from django.db.models import Q

from contexts.commercial.application import billing as commercial
from contexts.crm.application.companies import company_names
from contexts.delivery.application import facts as delivery
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.org.application import queries as org
from kernel.problems import Problem

from ..domain import figures
from ..domain.figures import Figure
from ..infrastructure.models import AgreementMonth, Burn, PersonWeek, ProjectMonth
from ..policies import CONTRACTS_READ, COST_CLASS, COST_READ, PROJECTS_READ, SCHEDULE_READ
from .refresh import ensure_built

MAX_MONTHS = 36


def month_range(start: str, end: str) -> tuple[date, date]:
    """Two YYYY-MM months, inclusive, at most three years apart."""
    try:
        first = date.fromisoformat(f"{start}-01")
        last = date.fromisoformat(f"{end}-01")
    except ValueError:
        raise Problem("validation.invalid", "Months are written YYYY-MM.",
                      errors=[{"field": "from", "code": "invalid_month"}]) from None  # fmt: skip
    months = (last.year - first.year) * 12 + last.month - first.month
    if months < 0 or months >= MAX_MONTHS:
        raise Problem("validation.invalid", "Choose up to 36 months, the first before the last.",
                      errors=[{"field": "to", "code": "invalid_range"}])  # fmt: skip
    return first, last


@dataclass
class _Sums:
    logged: int = 0
    approved: int = 0
    cost: int = 0
    uncosted: int = 0
    fee: int = 0
    fee_unconverted: int = 0
    expense: int = 0
    expense_unconverted: int = 0
    media: int = 0
    media_unconverted: int = 0
    shared: bool = False  # its agreement's fees are billed to no project or to several (L-15)

    def add(self, r: ProjectMonth) -> None:
        self.logged += r.logged_minutes
        self.approved += r.approved_minutes
        self.cost += r.cost_minor
        self.uncosted += r.uncosted_minutes
        self.fee += r.fee_minor
        self.fee_unconverted += r.fee_unconverted
        self.expense += r.expense_minor
        self.expense_unconverted += r.expense_unconverted
        self.media += r.media_minor
        self.media_unconverted += r.media_unconverted

    def add_fees(self, a: AgreementMonth) -> None:
        self.fee += a.fee_minor
        self.fee_unconverted += a.fee_unconverted

    def revenue(self) -> Figure:
        if self.shared:
            return Figure.unavailable(figures.SHARED_AGREEMENT)
        return figures.money(self.fee, self.fee_unconverted)

    def cost_figure(self) -> Figure:
        return figures.cost(self.cost, self.uncosted, figures.money(self.expense, self.expense_unconverted))


@dataclass(frozen=True)
class ProfitLine:
    id: uuid.UUID | None
    number: str
    name: str
    name_ar: str
    company_id: uuid.UUID | None
    logged_minutes: int
    approved_minutes: int
    revenue: Figure
    media: Figure  # the client's media budget: never revenue (L-16)
    cost: Figure | None  # None: the reader has no `COST`
    margin: Figure | None
    margin_bp: Figure | None


@dataclass(frozen=True)
class Profitability:
    start: date
    end: date
    lines: list[ProfitLine]
    total: ProfitLine
    refreshed_at: datetime
    cost_visible: bool


def _line(actor: Actor, key: uuid.UUID | None, number: str, names: tuple[str, str], company: uuid.UUID | None,
          s: _Sums) -> ProfitLine:  # fmt: skip
    revenue = s.revenue()
    media = figures.money(s.media, s.media_unconverted)
    name, name_ar = names
    if COST_CLASS not in actor.classes:
        return ProfitLine(key, number, name, name_ar, company, s.logged, s.approved, revenue, media, None, None, None)
    cost = s.cost_figure()
    return ProfitLine(key, number, name, name_ar, company, s.logged, s.approved, revenue, media, cost,
                      figures.margin(revenue, cost), figures.margin_bp(revenue, cost))  # fmt: skip


def profitability(actor: Actor, by: Literal["client", "agreement", "project"], start: str, end: str) -> Profitability:
    """Lines by client, agreement or project, and a total of everything in the range, the same in each grouping.

    By client, projects without a client are one "internal work" line; by agreement, work under no agreement is one
    line. By project, fees billed to an agreement that
    funds no project or several are one line of their own (id None): they are never shared out, so that line and
    the projects of such an agreement have no margin (L-15)."""
    first, last = month_range(start, end)
    refreshed = ensure_built()
    rows = list(ProjectMonth.objects.filter(scope_filter(actor, COST_READ, ProjectMonth), month__range=(first, last)))
    shared = [
        a for a in AgreementMonth.objects.filter(
            scope_filter(actor, COST_READ, AgreementMonth), month__range=(first, last)
        ).exclude(projects=1)
        if a.fee_minor or a.fee_unconverted
    ]  # fmt: skip
    everything = _Sums()
    for r in rows:
        everything.add(r)
    for a in shared:
        everything.add_fees(a)
    sums: dict[uuid.UUID | None, _Sums] = defaultdict(_Sums)
    if by == "project":
        shared_agreements = {a.agreement_id for a in shared}
        project_company: dict[uuid.UUID, uuid.UUID | None] = {}
        for r in rows:
            sums[r.project_id].add(r)
            project_company[r.project_id] = r.company_id
            if r.agreement_id in shared_agreements:
                sums[r.project_id].shared = True
        names = delivery.project_names(k for k in sums if k)
        lines = []
        for key, s in sums.items():
            number, name = names.get(key, ("", "")) if key else ("", "")
            lines.append(_line(actor, key, number, (name, name), project_company.get(key) if key else None, s))
        if shared:
            across = _Sums()
            for a in shared:
                across.add_fees(a)
            lines.append(_across(actor, across))
    elif by == "agreement":
        for r in rows:
            sums[r.agreement_id].add(r)
        for a in shared:
            sums[a.agreement_id].add_fees(a)
        refs = commercial.agreement_refs(k for k in sums if k)
        lines = []
        for key, s in sums.items():
            ref = refs.get(key) if key else None
            label = (ref.name, ref.name) if ref else ("", "")
            lines.append(_line(actor, key, ref.number if ref else "", label, ref.company_id if ref else None, s))
    else:
        for r in rows:
            sums[r.company_id].add(r)
        for a in shared:
            sums[a.company_id].add_fees(a)
        companies = company_names(k for k in sums if k)
        lines = [_line(actor, key, "", companies.get(key, ("", "")) if key else ("", ""), key, s)
                 for key, s in sums.items()]  # fmt: skip
    lines.sort(key=lambda li: (li.id is None, li.name.casefold(), li.number))
    total = _line(actor, None, "", ("", ""), None, everything)
    return Profitability(first, last, lines, total, refreshed.refreshed_at, COST_CLASS in actor.classes)


def _across(actor: Actor, s: _Sums) -> ProfitLine:
    """Fees not tied to one project: revenue, with no cost or margin of their own (the work is in the projects)."""
    revenue = s.revenue()
    media = figures.money(s.media, s.media_unconverted)
    if COST_CLASS not in actor.classes:
        return ProfitLine(None, "", "", "", None, 0, 0, revenue, media, None, None, None)
    na = Figure.unavailable(figures.SHARED_AGREEMENT)
    return ProfitLine(None, "", "", "", None, 0, 0, revenue, media, na, na, na)


# burn (FR-ANA-02) -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class BurnLine:
    kind: str
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID | None
    period_start: date | None
    period_end: date | None
    budget_minutes: int
    used_minutes: int
    burn_bp: Figure


def burns(actor: Actor, kind: Literal["project", "retainer"]) -> list[BurnLine]:
    ensure_built()
    permission = PROJECTS_READ if kind == "project" else CONTRACTS_READ
    rows = list(Burn.objects.filter(scope_filter(actor, permission, Burn), kind=kind))
    if kind == "project":
        names = delivery.project_names(r.subject_id for r in rows)
    else:
        names = {a.id: (a.number, a.name) for a in commercial.billable_agreements([r.subject_id for r in rows])}
    out = [
        BurnLine(r.kind, r.subject_id, *names.get(r.subject_id, ("", "")), r.company_id, r.period_start,
                 r.period_end, r.budget_minutes, r.used_minutes, figures.burn_bp(r.used_minutes, r.budget_minutes))
        for r in rows
    ]  # fmt: skip
    out.sort(key=lambda b: (-(b.burn_bp.value or 0), b.name.casefold()))
    return out


# utilization (FR-ANA-03) ------------------------------------------------------------------------------------------


@dataclass
class _Time:
    capacity: int = 0
    leave: int = 0
    logged: int = 0
    billable: int = 0
    booked: int = 0


@dataclass(frozen=True)
class UtilizationLine:
    id: uuid.UUID | None
    name: str
    name_ar: str
    capacity_minutes: int
    leave_minutes: int
    logged_minutes: int
    billable_minutes: int
    booked_minutes: int
    utilization_bp: Figure
    people: list[uuid.UUID] = field(default_factory=list)


@dataclass(frozen=True)
class Utilization:
    start: date
    end: date
    lines: list[UtilizationLine]
    total: UtilizationLine
    weeks: list[date]  # the weeks counted: none before the first time entry or booking anyone recorded


def _weeks_between(first: date, last: date) -> Q:
    """Weeks that start in the range [first, last]."""
    return Q(week_start__gte=first, week_start__lte=last)


def utilization(actor: Actor, by: Literal["person", "unit"], start: date, end: date) -> Utilization:
    if end < start or (end - start).days > 366:
        raise Problem("validation.invalid", "Choose up to one year, the start before the end.",
                      errors=[{"field": "to", "code": "invalid_range"}])  # fmt: skip
    ensure_built()
    rows = PersonWeek.objects.filter(scope_filter(actor, SCHEDULE_READ, PersonWeek), _weeks_between(start, end))
    groups: dict[uuid.UUID | None, _Time] = defaultdict(_Time)
    members: dict[uuid.UUID | None, set[uuid.UUID]] = defaultdict(set)
    weeks: set[date] = set()
    for r in rows:
        weeks.add(r.week_start)
        key = r.membership_id if by == "person" else r.unit_id
        t = groups[key]
        t.capacity += r.capacity_minutes
        t.leave += r.leave_minutes
        t.logged += r.logged_minutes
        t.billable += r.billable_minutes
        t.booked += r.booked_minutes
        members[key].add(r.membership_id)
    names: dict[uuid.UUID, tuple[str, str]]
    if by == "person":
        people = directory.members(k for k in groups if k)
        names = {k: (p.name, p.name) for k, p in people.items()}
    else:
        units = org.unit_refs(k for k in groups if k)
        names = {k: (u.name_en, u.name_ar) for k, u in units.items()}
    lines = []
    for key, t in groups.items():
        name, name_ar = names.get(key, ("", "")) if key else ("", "")
        lines.append(UtilizationLine(key, name, name_ar, t.capacity, t.leave, t.logged, t.billable, t.booked,
                                     figures.utilization_bp(t.billable, t.capacity), sorted(members[key])))  # fmt: skip
    lines.sort(key=lambda li: (li.id is None, li.name.casefold()))
    total = _Time()
    for t in groups.values():
        total.capacity += t.capacity
        total.leave += t.leave
        total.logged += t.logged
        total.billable += t.billable
        total.booked += t.booked
    return Utilization(start, end, lines, UtilizationLine(
        None, "", "", total.capacity, total.leave, total.logged, total.billable, total.booked,
        figures.utilization_bp(total.billable, total.capacity),
    ), sorted(weeks))  # fmt: skip
