"""Analytics API (S1.10, FR-ANA-01..03). Read-only; every figure carries its reasons when it is unavailable."""

import uuid
from dataclasses import asdict
from datetime import date
from typing import Literal

from django.http import HttpRequest
from ninja import Router, Schema
from ninja.params import P, QueryEx

from contexts.iam import policy
from kernel import clock

from ..application import home, reports
from ..domain.figures import Figure
from ..policies import CONTRACTS_READ, COST_READ, PROJECTS_READ, SCHEDULE_READ

router = Router(tags=["analytics"])
Reason = Literal[
    "missing_cost_rates",
    "shared_agreement",
    "missing_exchange_rate",
    "no_revenue",
    "no_capacity",
    "no_budget",
    "no_closed_deals",
    "no_target",
]
Month = QueryEx[str, P(alias="from", pattern=r"^(\d{4}-\d{2})?$")]
ToMonth = QueryEx[str, P(alias="to", pattern=r"^(\d{4}-\d{2})?$")]


class FigureOut(Schema):
    value: int | None  # minor units of EGP, minutes or basis points; null when unavailable
    reasons: list[Reason]


def _figure(f: Figure | None) -> FigureOut | None:
    return None if f is None else _known(f)


def _known(f: Figure) -> FigureOut:
    return FigureOut(value=f.value, reasons=list(f.reasons))  # type: ignore[arg-type]


class ProfitLineOut(Schema):
    id: uuid.UUID | None
    number: str
    name: str
    name_ar: str
    company_id: uuid.UUID | None
    logged_minutes: int
    approved_minutes: int
    revenue: FigureOut
    media: FigureOut
    cost: FigureOut | None  # absent for readers without COST
    margin: FigureOut | None
    margin_bp: FigureOut | None


class ProfitabilityOut(Schema):
    start: date
    end: date
    currency: str
    cost_visible: bool
    refreshed_at: str
    lines: list[ProfitLineOut]
    total: ProfitLineOut


def _profit_line(line: reports.ProfitLine) -> ProfitLineOut:
    data = asdict(line)
    for key in ("revenue", "media", "cost", "margin", "margin_bp"):
        data[key] = _figure(getattr(line, key))
    return ProfitLineOut.model_validate(data)


@router.get("/analytics/profitability", response=ProfitabilityOut)
@policy.permission(COST_READ)
def profitability(
    request: HttpRequest,
    start: Month = "",
    end: ToMonth = "",
    by: Literal["client", "agreement", "project"] = "client",
) -> ProfitabilityOut:
    """Revenue, cost and margin by client, agreement or project for whole months, this month by default (FR-ANA-01;
    L-15, L-16, N-17). The total is the same in each grouping."""
    this_month = clock.now().strftime("%Y-%m")
    found = reports.profitability(policy.current_actor(request), by, start or this_month, end or start or this_month)
    return ProfitabilityOut(
        start=found.start, end=found.end, currency="EGP", cost_visible=found.cost_visible,
        refreshed_at=found.refreshed_at.isoformat(),
        lines=[_profit_line(li) for li in found.lines], total=_profit_line(found.total),
    )  # fmt: skip


class BurnOut(Schema):
    kind: Literal["project", "retainer"]
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID | None
    period_start: date | None
    period_end: date | None
    budget_minutes: int
    used_minutes: int
    burn_bp: FigureOut


@router.get("/analytics/burn", response=list[BurnOut])
@policy.permission(PROJECTS_READ, CONTRACTS_READ)
def burn(request: HttpRequest, kind: Literal["project", "retainer"] = "project") -> list[BurnOut]:
    """How much of each project budget, or of each retainer's current allowance, is used (FR-ANA-02)."""
    actor = policy.current_actor(request)
    if not actor.scopes(PROJECTS_READ if kind == "project" else CONTRACTS_READ):
        return []
    out = []
    for line in reports.burns(actor, kind):
        data = asdict(line)
        data["burn_bp"] = _figure(line.burn_bp)
        out.append(BurnOut.model_validate(data))
    return out


class UtilizationLineOut(Schema):
    id: uuid.UUID | None
    name: str
    name_ar: str
    capacity_minutes: int
    leave_minutes: int
    logged_minutes: int
    billable_minutes: int
    booked_minutes: int
    utilization_bp: FigureOut


class UtilizationOut(Schema):
    start: date
    end: date
    lines: list[UtilizationLineOut]
    total: UtilizationLineOut
    weeks: list[date]  # the weeks counted (none before the first time entry or booking)


def _utilization_line(line: reports.UtilizationLine) -> UtilizationLineOut:
    data = asdict(line)
    data.pop("people")
    data["utilization_bp"] = _figure(line.utilization_bp)
    return UtilizationLineOut.model_validate(data)


@router.get("/analytics/utilization", response=UtilizationOut)
@policy.permission(SCHEDULE_READ)
def utilization(
    request: HttpRequest,
    start: QueryEx[date | None, P(alias="from")] = None,
    end: QueryEx[date | None, P(alias="to")] = None,
    by: Literal["person", "unit"] = "person",
) -> UtilizationOut:
    """Billable time over capacity, leave and holidays excluded, for the weeks starting in the range (FR-ANA-03);
    this month by default."""
    today = clock.now().date()
    first = start or today.replace(day=1)
    found = reports.utilization(policy.current_actor(request), by, first, end or max(today, first))
    return UtilizationOut(start=found.start, end=found.end, lines=[_utilization_line(li) for li in found.lines],
                          total=_utilization_line(found.total), weeks=found.weeks)  # fmt: skip


# role homes (FR-ANA-05) ------------------------------------------------------------------------------------------

View = Literal["owner", "finance", "operations", "people", "sales", "account", "project", "member"]


class HomeTileOut(Schema):
    key: str
    unit: Literal["money", "percent", "count"]
    restricted: bool  # the person may not see this figure
    current: FigureOut | None
    previous: FigureOut | None  # null: no comparison
    detail: FigureOut | None  # the pipeline's unweighted total
    as_of_today: bool  # a figure of today, whatever the period


class HomeAttentionOut(Schema):
    key: str
    count: int


class HomeRankLineOut(Schema):
    id: uuid.UUID | None
    name: str
    name_ar: str
    revenue: FigureOut
    margin_bp: FigureOut | None
    previous_margin_bp: FigureOut | None


class HomeCapacityCellOut(Schema):
    week_start: date
    capacity_minutes: int
    confirmed_minutes: int
    tentative_minutes: int


class HomeCapacityRowOut(Schema):
    id: uuid.UUID | None
    name: str
    name_ar: str
    people: int
    cells: list[HomeCapacityCellOut]


class HomeBudgetLineOut(Schema):
    kind: Literal["project", "retainer"]
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID | None
    budget_minutes: int
    used_minutes: int
    burn_bp: FigureOut


class HomeStageOut(Schema):
    id: uuid.UUID
    name: str
    name_ar: str
    count: int
    value: FigureOut
    weighted: FigureOut


class HomeAwayOut(Schema):
    membership_id: uuid.UUID
    name: str
    type_name: str
    type_name_ar: str
    start_date: date
    end_date: date


class HomeTaskOut(Schema):
    id: uuid.UUID
    title: str
    project_id: uuid.UUID | None
    project_name: str
    due_date: date | None
    status: str
    when: Literal["overdue", "today", "week", "later"]


class HomeLeaveOut(Schema):
    leave_type_id: uuid.UUID
    name: str
    name_ar: str
    available: str  # days, exact
    granted: str


class HomeOut(Schema):
    view: View | None  # null: no home for this person yet
    views: list[View]  # the homes this person may open, the default first
    start: date | None
    end: date | None
    compare_start: date | None
    compare_end: date | None
    currency: str
    refreshed_at: str | None
    tiles: list[HomeTileOut]
    attention: list[HomeAttentionOut]
    ranking: list[HomeRankLineOut] | None
    capacity: list[HomeCapacityRowOut] | None
    ageing: list[FigureOut] | None  # not due yet, then 1-30, 31-60, 61-90 and more than 90 days late
    budgets: list[HomeBudgetLineOut] | None  # projects and retainers at 80% or more, the most used first
    stages: list[HomeStageOut] | None  # the open pipeline by stage
    away: list[HomeAwayOut] | None  # approved leave in the next two weeks
    tasks: list[HomeTaskOut] | None  # one's open tasks, the most urgent first
    leave: list[HomeLeaveOut] | None  # one's leave left this year


def _tile(t: home.Tile) -> HomeTileOut:
    return HomeTileOut(key=t.key, unit=t.unit, restricted=t.current is None, current=_figure(t.current),
                   previous=_figure(t.previous), detail=_figure(t.detail), as_of_today=t.as_of_today)  # fmt: skip


@router.get("/home", response=HomeOut)
@policy.member()
def role_home(
    request: HttpRequest,
    view: View | None = None,
    start: Month = "",
    end: ToMonth = "",
    compare: Literal["previous", "year", "none"] = "previous",
) -> HomeOut:
    """A role's home: figures for whole months (this month by default) compared with the months before or a year
    earlier, what needs attention, and the lists of that home (FR-ANA-05). Unknown or forbidden homes fall back to
    the person's default."""
    this_month = clock.now().strftime("%Y-%m")
    try:
        found = home.home(policy.current_actor(request), view, start or this_month, end or start or this_month,
                          compare)  # fmt: skip
    except home.NoHome:
        return HomeOut(view=None, views=[], start=None, end=None, compare_start=None, compare_end=None,
                       currency="EGP", refreshed_at=None, tiles=[], attention=[], ranking=None, capacity=None,
                       ageing=None, budgets=None, stages=None, away=None, tasks=None, leave=None)  # fmt: skip
    return HomeOut(
        view=found.view, views=found.views, start=found.current.start, end=found.current.end,
        compare_start=found.previous.start if found.previous else None,
        compare_end=found.previous.end if found.previous else None,
        currency="EGP", refreshed_at=found.refreshed_at.isoformat(),
        tiles=[_tile(t) for t in found.tiles],
        attention=[HomeAttentionOut(key=a.key, count=a.count) for a in found.attention],
        ranking=None if found.ranking is None else [
            HomeRankLineOut(id=li.id, name=li.name, name_ar=li.name_ar, revenue=_known(li.revenue),
                        margin_bp=_figure(li.margin_bp), previous_margin_bp=_figure(li.previous_margin_bp))
            for li in found.ranking
        ],
        capacity=None if found.capacity is None
        else [HomeCapacityRowOut.model_validate(asdict(r)) for r in found.capacity],
        ageing=None if found.ageing is None else [_known(f) for f in found.ageing],
        budgets=None if found.budgets is None else [
            HomeBudgetLineOut(kind=b.kind, id=b.id, number=b.number, name=b.name, company_id=b.company_id,
                              budget_minutes=b.budget_minutes, used_minutes=b.used_minutes, burn_bp=_known(b.burn_bp))
            for b in found.budgets
        ],
        stages=None if found.stages is None else [
            HomeStageOut(id=s.id, name=s.name, name_ar=s.name_ar, count=s.count, value=_known(s.value),
                         weighted=_known(s.weighted))
            for s in found.stages
        ],
        away=None if found.away is None else [HomeAwayOut.model_validate(asdict(a)) for a in found.away],
        tasks=None if found.tasks is None else [HomeTaskOut.model_validate(asdict(t)) for t in found.tasks],
        leave=None if found.leave is None else [HomeLeaveOut.model_validate(asdict(li)) for li in found.leave],
    )  # fmt: skip
