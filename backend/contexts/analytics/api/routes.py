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

from ..application import reports
from ..domain.figures import Figure
from ..policies import CONTRACTS_READ, COST_READ, PROJECTS_READ, SCHEDULE_READ

router = Router(tags=["analytics"])
Reason = Literal[
    "missing_cost_rates", "shared_agreement", "missing_exchange_rate", "no_revenue", "no_capacity", "no_budget"
]
Month = QueryEx[str, P(alias="from", pattern=r"^(\d{4}-\d{2})?$")]
ToMonth = QueryEx[str, P(alias="to", pattern=r"^(\d{4}-\d{2})?$")]


class FigureOut(Schema):
    value: int | None  # minor units of EGP, minutes or basis points; null when unavailable
    reasons: list[Reason]


def _figure(f: Figure | None) -> FigureOut | None:
    return None if f is None else FigureOut(value=f.value, reasons=list(f.reasons))  # type: ignore[arg-type]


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
