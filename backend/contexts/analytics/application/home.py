"""Role homes (FR-ANA-05; SCREEN_SPECIFICATIONS S-03 to S-10): the figures each role starts the week with.

One endpoint serves every home. Which homes a person may open follows their permissions, so custom role templates get
the homes their permissions allow; the built-in roles each have a default (ADR-0044). Every figure comes from a read
model or a source query the person may read: a tile they may not see is "restricted", a figure without its inputs is
"unavailable" with the reasons, never zero (L-15, N-17).

Money figures cover whole months, as the read models do (ADR-0041), and compare with the months before or the same
months a year earlier. Figures that only exist as of today (what clients owe, the open pipeline) have no comparison:
pipeline snapshots come in R2 (FR-ANA-04).
"""

import uuid
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from contexts.approvals.application import engine as approvals
from contexts.billing.application import einvoices
from contexts.billing.application import payments as billing
from contexts.crm.application import activities as crm_activities
from contexts.crm.application import opportunities as crm
from contexts.crm.application import targets as sales
from contexts.delivery.application import facts as delivery
from contexts.delivery.application import tasks as delivery_tasks
from contexts.expenses.application import expenses
from contexts.iam import directory
from contexts.iam.policy import Actor
from contexts.people.application import leave, profiles
from contexts.people.application import schedule as people_schedule
from contexts.resourcing.application import bookings as resourcing
from contexts.resourcing.application import time as timesheets
from kernel import clock

from ..domain import figures
from ..domain.figures import Figure
from ..infrastructure.projections import Money
from ..policies import CONTRACTS_READ, COST_CLASS, COST_READ, PROJECTS_READ, SCHEDULE_READ
from . import reports
from .refresh import ensure_built

INVOICES_READ = "finance.invoices:read"
PAYMENTS_READ = "finance.payments:read"
PIPELINE_READ = "crm.pipeline:read"
COMPANIES_READ = "crm.companies:read"
SCHEDULE_MANAGE = "resourcing.schedule:manage"
PROJECTS_MANAGE = "delivery.projects:manage"
PROFILES_READ = "people.profiles:read"
LEAVE_APPROVE = "people.leave:approve"
TIME_READ = "time:read"
REPORTS_READ = "sales.reports:read"
OPEN_TASK = ("backlog", "to_do", "in_progress", "in_review")
AWAY_DAYS = 14  # the HR home lists who is away in the next two weeks
MY_TASKS = 30

View = Literal["owner", "finance", "operations", "people", "sales", "account", "project", "member"]
# The order decides the default when someone holds several roles, or a custom one.
VIEWS: tuple[View, ...] = ("owner", "finance", "operations", "people", "sales", "account", "project", "member")
BUILT: frozenset[View] = frozenset(VIEWS)  # S1.10b parts 1 to 3
ROLE_VIEWS: dict[str, View] = {
    "owner": "owner",
    "executive": "owner",
    "finance_manager": "finance",
    "finance_staff": "finance",
    "operations_manager": "operations",
    "department_head": "operations",
    "team_lead": "operations",
    "hr_manager": "people",
    "sales_director": "sales",
    "sales_manager": "sales",
    "sales_team_lead": "sales",
    "sales_rep": "sales",
    "account_manager": "account",
    "project_manager": "project",
    "team_member": "member",
    "contractor": "member",
}
Compare = Literal["previous", "year", "none"]
CAPACITY_WEEKS = 4
DONE = 10000  # 100%, in basis points


def _gates() -> dict[View, Callable[[Actor], bool]]:
    return {
        "owner": lambda a: "A" in a.scopes(COST_READ),
        "finance": lambda a: "A" in (a.scopes(INVOICES_READ) | a.scopes(PAYMENTS_READ)),
        "operations": lambda a: bool(a.scopes(SCHEDULE_MANAGE) & {"A", "D", "T"}),
        "people": lambda a: "A" in a.scopes(PROFILES_READ) and "A" in a.scopes(LEAVE_APPROVE),
        "sales": lambda a: bool(a.scopes(PIPELINE_READ)),
        "account": lambda a: "C" in a.scopes(COMPANIES_READ),
        "project": lambda a: bool(a.scopes(PROJECTS_MANAGE)),
        "member": lambda a: a.member_type in ("staff", "contractor"),
    }


def views(actor: Actor) -> list[View]:
    """The homes this person may open, the default first."""
    gates = _gates()
    allowed = [v for v in VIEWS if v in BUILT and gates[v](actor)]
    preferred = [ROLE_VIEWS[r] for r in actor.roles if r in ROLE_VIEWS]
    default = next((v for v in VIEWS if v in preferred and v in allowed), allowed[0] if allowed else None)
    return [default, *(v for v in allowed if v != default)] if default else []


# periods -------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Period:
    start: date  # the first day of the first month
    end: date  # the last day of the last month

    @property
    def months(self) -> int:
        return (self.end.year - self.start.year) * 12 + self.end.month - self.start.month + 1

    @property
    def month_strings(self) -> tuple[str, str]:
        return self.start.strftime("%Y-%m"), self.end.strftime("%Y-%m")


def _month_end(first: date) -> date:
    following = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    return following - timedelta(days=1)


def _shift(first: date, months: int) -> date:
    index = first.year * 12 + first.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def period(start: str, end: str) -> Period:
    first, last = reports.month_range(start, end)
    return Period(first, _month_end(last))


def compared(current: Period, compare: Compare) -> Period | None:
    if compare == "none":
        return None
    months = -current.months if compare == "previous" else -12
    first = _shift(current.start, months)
    return Period(first, _month_end(_shift(first, current.months - 1)))


# what a home shows ---------------------------------------------------------------------------------------------------

Unit = Literal["money", "percent", "count"]


@dataclass(frozen=True)
class Tile:
    key: str
    unit: Unit
    current: Figure | None  # None: the person may not see it
    previous: Figure | None = None  # None: no comparison (as of today, restricted, or none asked)
    detail: Figure | None = None  # the pipeline's unweighted total
    as_of_today: bool = False


@dataclass(frozen=True)
class Attention:
    key: str
    count: int


@dataclass(frozen=True)
class RankLine:
    id: uuid.UUID | None  # None: work for no client
    name: str
    name_ar: str
    revenue: Figure
    margin_bp: Figure | None  # None: the person has no `COST`
    previous_margin_bp: Figure | None


@dataclass(frozen=True)
class CapacityCell:
    week_start: date
    capacity_minutes: int
    confirmed_minutes: int
    tentative_minutes: int  # never part of confirmed (N-11)


@dataclass(frozen=True)
class CapacityRow:
    id: uuid.UUID | None  # the team; None: people with no team
    name: str
    name_ar: str
    people: int
    cells: list[CapacityCell]


@dataclass(frozen=True)
class BudgetLine:
    """A project budget or a retainer allowance at 80% or more (FR-ANA-02)."""

    kind: Literal["project", "retainer"]
    id: uuid.UUID
    number: str
    name: str
    company_id: uuid.UUID | None
    budget_minutes: int
    used_minutes: int
    burn_bp: Figure


@dataclass(frozen=True)
class StageLine:
    """The open pipeline at one stage, in EGP."""

    id: uuid.UUID
    name: str
    name_ar: str
    count: int
    value: Figure
    weighted: Figure


@dataclass(frozen=True)
class AwayLine:
    """Someone away on approved leave in the next two weeks (the reason is never shown here)."""

    membership_id: uuid.UUID
    name: str
    type_name: str
    type_name_ar: str
    start_date: date
    end_date: date


@dataclass(frozen=True)
class MyTask:
    id: uuid.UUID
    title: str
    project_id: uuid.UUID | None
    project_name: str
    due_date: date | None
    status: str
    when: Literal["overdue", "today", "week", "later"]


@dataclass(frozen=True)
class LeaveLeft:
    leave_type_id: uuid.UUID
    name: str
    name_ar: str
    available: str  # days, exact (e.g. "12.5")
    granted: str


@dataclass(frozen=True)
class Home:
    view: View
    views: list[View]
    current: Period
    previous: Period | None
    refreshed_at: datetime
    tiles: list[Tile]
    attention: list[Attention]
    ranking: list[RankLine] | None = None
    capacity: list[CapacityRow] | None = None
    ageing: list[Figure] | None = None  # receivables: not due yet, then 1-30, 31-60, 61-90, over 90 days late
    budgets: list[BudgetLine] | None = None  # projects and retainers nearly or fully used, the most used first
    stages: list[StageLine] | None = None  # the open pipeline by stage
    away: list[AwayLine] | None = None  # who is away in the next two weeks
    tasks: list[MyTask] | None = None  # one's open tasks, the most urgent first
    leave: list[LeaveLeft] | None = None  # one's leave left this year


# figures -------------------------------------------------------------------------------------------------------------


class _Figures:
    """The figures of one request: each source is read once, whichever tiles use it."""

    def __init__(self, actor: Actor, current: Period, previous: Period | None) -> None:
        self.actor = actor
        self.current = current
        self.previous = previous
        self.today = clock.now().date()
        self.money = Money()
        self._profit: dict[Period, reports.Profitability] = {}
        self._receivables: list[billing.Receivable] | None = None
        self._work: delivery.WorkWaiting | None = None
        self._capacity: resourcing.CapacityView | None = None
        self._sales: dict[Period, sales.Results] = {}
        self._away: list[leave.RequestView] | None = None
        self._tasks: list[MyTask] | None = None

    def can(self, permission: str) -> bool:
        return bool(self.actor.scopes(permission))

    def profit(self, p: Period) -> reports.Profitability:
        if p not in self._profit:
            self._profit[p] = reports.profitability(self.actor, "client", *p.month_strings)
        return self._profit[p]

    def receivables(self) -> list[billing.Receivable]:
        if self._receivables is None:
            self._receivables = billing.receivables(self.actor)
        return self._receivables

    def work(self) -> delivery.WorkWaiting:
        if self._work is None:
            self._work = delivery.work_waiting(self.actor, self.today)
        return self._work

    def capacity_view(self) -> resourcing.CapacityView:
        if self._capacity is None:
            self._capacity = resourcing.capacity(self.actor, self.today, CAPACITY_WEEKS)
        return self._capacity

    def flow(self, key: str, unit: Unit, read: Callable[[Period], Figure]) -> Tile:
        return Tile(key, unit, read(self.current), read(self.previous) if self.previous else None)

    # money from the read models

    def revenue(self) -> Tile:
        if not self.can(COST_READ):
            return Tile("revenue", "money", None)
        return self.flow("revenue", "money", lambda p: self.profit(p).total.revenue)

    def margin(self) -> Tile:
        if not self.can(COST_READ) or COST_CLASS not in self.actor.classes:
            return Tile("margin", "percent", None)
        return self.flow("margin", "percent", lambda p: self.profit(p).total.margin_bp or Figure.unavailable())

    # money from billing

    def cash_collected(self) -> Tile:
        if not self.can(PAYMENTS_READ):
            return Tile("cash_collected", "money", None)

        def read(p: Period) -> Figure:
            amounts = [self.money.egp(r.amount_minor, r.currency, r.received_on)
                       for r in billing.received(self.actor, p.start, p.end)]  # fmt: skip
            return _egp_sum(amounts)

        return self.flow("cash_collected", "money", read)

    def _owed(self, buckets: slice) -> Figure:
        return _egp_sum([self.money.egp(sum(r.buckets_minor[buckets]), r.currency, self.today)
                         for r in self.receivables() if sum(r.buckets_minor[buckets])])  # fmt: skip

    def receivables_total(self) -> Tile:
        if not self.can(PAYMENTS_READ):
            return Tile("receivables", "money", None, as_of_today=True)
        return Tile("receivables", "money", self._owed(slice(None)), as_of_today=True)

    def overdue(self) -> Tile:
        if not self.can(PAYMENTS_READ):
            return Tile("overdue", "money", None, as_of_today=True)
        return Tile("overdue", "money", self._owed(slice(1, None)), as_of_today=True)

    def ageing(self) -> list[Figure] | None:
        if not self.can(PAYMENTS_READ):
            return None
        return [self._owed(slice(i, i + 1)) for i in range(len(billing.BUCKETS) + 1)]

    # people's time

    def utilization(self) -> Tile:
        if not self.can(SCHEDULE_READ):
            return Tile("utilization", "percent", None)

        def read(p: Period) -> Figure:
            last = min(p.end, self.today)  # weeks still to come have capacity and no time yet
            if last < p.start:
                return Figure.unavailable(figures.NO_CAPACITY)
            return reports.utilization(self.actor, "unit", p.start, last).total.utilization_bp

        return self.flow("utilization", "percent", read)

    def timesheets_last_week(self) -> Tile:
        """Of the people expected to work last week, the share who submitted their timesheet (agency-wide)."""
        if "A" not in self.actor.scopes(TIME_READ):
            return Tile("timesheets_last_week", "percent", None)
        week = resourcing.week_start(self.today) - timedelta(days=7)
        capacity = people_schedule.weekly_capacity(directory.active_workers(), [(week, week + timedelta(days=6))])
        expected = {m for m, cells in capacity.items() if cells and cells[0].minutes > 0}
        if not expected:
            return Tile("timesheets_last_week", "percent", Figure.unavailable(figures.NO_CAPACITY))
        handed = timesheets.handed_in(week, expected)
        return Tile("timesheets_last_week", "percent", Figure.known(len(handed) * DONE // len(expected)))

    def capacity_booked(self) -> Tile:
        """Confirmed work over capacity in the next four weeks, for the people the person plans (tentative apart)."""
        if not self.can(SCHEDULE_READ):
            return Tile("capacity_booked", "percent", None, as_of_today=True)
        totals = self.capacity_view().totals
        capacity = sum(c.capacity_minutes for c in totals)
        if not capacity:
            return Tile("capacity_booked", "percent", Figure.unavailable(figures.NO_CAPACITY), as_of_today=True)
        confirmed = sum(c.confirmed_minutes for c in totals)
        return Tile("capacity_booked", "percent", Figure.known(confirmed * DONE // capacity), as_of_today=True)

    # work waiting

    def tasks_overdue_tile(self) -> Tile:
        return Tile("tasks_overdue", "count", Figure.known(self.work().overdue), as_of_today=True)

    def in_review_tile(self) -> Tile:
        return Tile("in_review", "count", Figure.known(self.work().in_review), as_of_today=True)

    # the pipeline

    def pipeline(self) -> Tile:
        if not self.can(PIPELINE_READ):
            return Tile("pipeline", "money", None, as_of_today=True)
        values = crm.open_values(self.actor)
        weighted = _egp_sum([self.money.egp(v.weighted_minor, v.currency, self.today) for v in values])
        total = _egp_sum([self.money.egp(v.value_minor, v.currency, self.today) for v in values])
        return Tile("pipeline", "money", weighted, detail=total, as_of_today=True)

    # lists

    def ranking(self) -> list[RankLine] | None:
        """Clients by margin, lowest first (the ones to look at), with the margin of the period compared."""
        if not self.can(COST_READ):
            return None
        now = self.profit(self.current)
        before = {li.id: li.margin_bp for li in self.profit(self.previous).lines} if self.previous else {}
        lines = [RankLine(li.id, li.name, li.name_ar, li.revenue, li.margin_bp, before.get(li.id))
                 for li in now.lines if li.revenue.value != 0]  # fmt: skip
        if now.cost_visible:
            lines.sort(key=lambda li: (li.margin_bp is None or li.margin_bp.value is None,
                                       li.margin_bp.value if li.margin_bp else 0, li.name.casefold()))  # fmt: skip
        else:
            lines.sort(key=lambda li: (li.revenue.value is None, -(li.revenue.value or 0), li.name.casefold()))
        return lines

    def capacity(self) -> list[CapacityRow] | None:
        """The next four weeks by team: capacity after leave, confirmed and tentative work."""
        if not self.can(SCHEDULE_READ):
            return None
        view = self.capacity_view()
        teams: dict[uuid.UUID | None, list[resourcing.PersonRow]] = defaultdict(list)
        for row in view.people:
            teams[row.unit.id if row.unit else None].append(row)
        out = []
        for key, rows in teams.items():
            unit = rows[0].unit
            cells = [
                CapacityCell(start, sum(r.cells[i].capacity_minutes for r in rows),
                             sum(r.cells[i].confirmed_minutes for r in rows),
                             sum(r.cells[i].tentative_minutes for r in rows))
                for i, (start, _) in enumerate(view.weeks)
            ]  # fmt: skip
            out.append(CapacityRow(key, unit.name_en if unit else "", unit.name_ar if unit else "", len(rows), cells))
        out.sort(key=lambda r: (r.id is None, r.name.casefold()))
        return out

    def budgets(self, kinds: tuple[Literal["project", "retainer"], ...]) -> list[BudgetLine] | None:
        shown = [k for k in kinds if self.can(PROJECTS_READ if k == "project" else CONTRACTS_READ)]
        if not shown:
            return None
        nearly = figures.THRESHOLDS[0]
        lines = [BudgetLine(b.kind, b.id, b.number, b.name, b.company_id, b.budget_minutes,  # type: ignore[arg-type]
                            b.used_minutes, b.burn_bp)
                 for k in shown for b in reports.burns(self.actor, k) if (b.burn_bp.value or 0) >= nearly]  # fmt: skip
        lines.sort(key=lambda b: (-(b.burn_bp.value or 0), b.name.casefold()))
        return lines

    # sales

    def sales_results(self, p: Period) -> sales.Results:
        if p not in self._sales:
            self._sales[p] = sales.results(self.actor, p.start, p.end)
        return self._sales[p]

    def won(self) -> Tile:
        if not self.can(REPORTS_READ):
            return Tile("won", "money", None)

        def read(p: Period) -> Figure:
            last = p.end  # amounts are converted at the rate of the period's last day
            return _egp_sum([self.money.egp(v, c, min(last, self.today))
                             for c, v in self.sales_results(p).won_minor.items()])  # fmt: skip

        return self.flow("won", "money", read)

    def win_rate(self) -> Tile:
        if not self.can(REPORTS_READ):
            return Tile("win_rate", "percent", None)

        def read(p: Period) -> Figure:
            r = self.sales_results(p)
            closed = r.won_count + r.lost_count
            if not closed:
                return Figure.unavailable(figures.NO_CLOSED_DEALS)
            return Figure.known(r.won_count * DONE // closed)

        return self.flow("win_rate", "percent", read)

    def target(self) -> Tile:
        """Won over the targets of the people one may see, for the period."""
        if not self.can(REPORTS_READ):
            return Tile("target", "percent", None)

        def read(p: Period) -> Figure:
            r = self.sales_results(p)
            day = min(p.end, self.today)
            goal = _egp_sum([self.money.egp(v, c, day) for c, v in r.target_minor.items()])
            if goal.value is None:
                return goal
            if not goal.value:
                return Figure.unavailable(figures.NO_TARGET)
            won = _egp_sum([self.money.egp(v, c, day) for c, v in r.won_minor.items()])
            return won if won.value is None else Figure.known(won.value * DONE // goal.value)

        return self.flow("target", "percent", read)

    def stages(self) -> list[StageLine] | None:
        if not self.can(PIPELINE_READ):
            return None
        grouped: dict[uuid.UUID, list[crm.StageValue]] = defaultdict(list)
        for row in crm.open_by_stage(self.actor):
            grouped[row.stage_id].append(row)
        out = []
        for stage_id, rows in grouped.items():
            value = _egp_sum([self.money.egp(r.value_minor, r.currency, self.today) for r in rows])
            weighted = _egp_sum([self.money.egp(r.weighted_minor, r.currency, self.today) for r in rows])
            first = rows[0]
            out.append(StageLine(stage_id, first.name_en, first.name_ar, sum(r.count for r in rows), value, weighted))
        return out  # already in stage order

    def deals_past_close(self) -> Attention | None:
        return (
            Attention("deals_past_close", crm.past_close(self.actor, self.today)) if self.can(PIPELINE_READ) else None
        )

    def activities_overdue(self) -> Attention | None:
        if not self.can(PIPELINE_READ):
            return None
        return Attention("activities_overdue", crm_activities.overdue(self.actor, clock.now()))

    # people

    def headcount(self) -> Tile:
        if not self.can(PROFILES_READ):
            return Tile("headcount", "count", None, as_of_today=True)
        return Tile("headcount", "count", Figure.known(profiles.headcount(self.actor)), as_of_today=True)

    def away_list(self) -> list[leave.RequestView]:
        if self._away is None:
            last = self.today + timedelta(days=AWAY_DAYS - 1)
            self._away = leave.team_requests(self.actor, start=self.today, end=last)
        return self._away

    def on_leave_today(self) -> Tile:
        if not self.can(LEAVE_APPROVE):
            return Tile("on_leave_today", "count", None, as_of_today=True)
        today = [r for r in self.away_list() if r.status == "approved" and r.start_date <= self.today]
        return Tile("on_leave_today", "count", Figure.known(len({r.membership_id for r in today})), as_of_today=True)

    def leave_pending(self) -> Tile:
        if not self.can(LEAVE_APPROVE):
            return Tile("leave_pending", "count", None, as_of_today=True)
        pending = leave.team_requests(self.actor, start=self.today)
        return Tile("leave_pending", "count", Figure.known(sum(r.status == "pending" for r in pending)),
                    as_of_today=True)  # fmt: skip

    def away(self) -> list[AwayLine] | None:
        if not self.can(LEAVE_APPROVE):
            return None
        return [AwayLine(r.membership_id, r.person, r.type_name_en, r.type_name_ar, r.start_date, r.end_date)
                for r in self.away_list() if r.status == "approved"]  # fmt: skip

    # one's own work (S-08)

    def my_tasks(self) -> list[MyTask]:
        if self._tasks is None:
            week_end = resourcing.week_start(self.today) + timedelta(days=6)  # the organization's work week
            out = []
            for t in delivery_tasks.list_tasks(self.actor, mine=True):
                if t.status not in OPEN_TASK:
                    continue
                due = t.due_date
                when: Literal["overdue", "today", "week", "later"] = (
                    "later" if due is None or due > week_end
                    else "overdue" if due < self.today else "today" if due == self.today else "week"
                )  # fmt: skip
                out.append(MyTask(t.id, t.title, t.project_id, t.project_name, due, t.status, when))
            order = {"overdue": 0, "today": 1, "week": 2, "later": 3}
            out.sort(key=lambda m: (order[m.when], m.due_date is None, m.due_date or self.today, m.title.casefold()))
            self._tasks = out
        return self._tasks

    def my_count(self, when: Literal["overdue", "week"]) -> Tile:
        found = [m for m in self.my_tasks() if m.when == when or (when == "week" and m.when == "today")]
        return Tile(f"my_{when}", "count", Figure.known(len(found)), as_of_today=True)

    def my_booked(self) -> Tile:
        """Confirmed work over one's own capacity this week."""
        mine = next((p for p in self.capacity_view().people if p.membership_id == self.actor.membership_id), None)
        cell = mine.cells[0] if mine and mine.cells else None
        if cell is None or not cell.capacity_minutes:
            return Tile("my_booked", "percent", Figure.unavailable(figures.NO_CAPACITY), as_of_today=True)
        return Tile("my_booked", "percent", Figure.known(cell.confirmed_minutes * DONE // cell.capacity_minutes),
                    as_of_today=True)  # fmt: skip

    def my_timesheet(self) -> Attention:
        """Last week's timesheet, when one was expected to work and has not handed it in."""
        week = resourcing.week_start(self.today) - timedelta(days=7)
        me = self.actor.membership_id
        capacity = people_schedule.weekly_capacity({me}, [(week, week + timedelta(days=6))])
        expected = bool(capacity.get(me)) and capacity[me][0].minutes > 0
        return Attention("my_timesheet", int(expected and me not in timesheets.handed_in(week, {me})))

    def my_leave(self) -> list[LeaveLeft]:
        return [LeaveLeft(b.leave_type_id, b.name_en, b.name_ar, str(b.available.normalize()),
                          str(b.granted.normalize()))
                for b in leave.balances(self.actor, None, self.today.year)]  # fmt: skip

    # what needs attention

    def burns_over(self, kind: Literal["project", "retainer"]) -> Attention | None:
        if not self.can(PROJECTS_READ if kind == "project" else CONTRACTS_READ):
            return None
        over = sum(1 for b in reports.burns(self.actor, kind) if (b.burn_bp.value or 0) >= DONE)
        return Attention(f"{kind}s_over", over)

    def approvals(self) -> Attention:
        return Attention("approvals", len(approvals.inbox(self.actor)))

    def einvoices_rejected(self) -> Attention | None:
        return Attention("einvoices_rejected", einvoices.rejected(self.actor)) if self.can(INVOICES_READ) else None

    def clients_overdue(self) -> Attention | None:
        if not self.can(PAYMENTS_READ):
            return None
        return Attention("clients_overdue", len({r.company_id for r in self.receivables() if sum(r.buckets_minor[1:])}))

    def timesheets_waiting(self) -> Attention | None:
        return Attention("timesheets_waiting", timesheets.waiting(self.actor)) if self.can(TIME_READ) else None

    def over_allocated(self) -> Attention | None:
        if not self.can(SCHEDULE_READ):
            return None
        return Attention("over_allocated", self.capacity_view().over_allocated)

    def tasks_overdue(self) -> Attention:
        return Attention("tasks_overdue", self.work().overdue)

    def client_reviews(self) -> Attention:
        return Attention("client_reviews", self.work().client_reviews)

    def expenses_waiting(self) -> Attention:
        return Attention("expenses_waiting", expenses.waiting(self.actor))


def _egp_sum(amounts: list[int | None]) -> Figure:
    if any(a is None for a in amounts):
        return Figure.unavailable(figures.MISSING_EXCHANGE_RATE)
    return Figure.known(sum(a or 0 for a in amounts))


def _attention(items: list[Attention | None]) -> list[Attention]:
    """Only what needs someone: an empty list means nothing does."""
    return [a for a in items if a is not None and a.count]


# the homes -----------------------------------------------------------------------------------------------------------


def _owner(f: _Figures) -> dict[str, object]:
    return {
        "tiles": [f.revenue(), f.margin(), f.cash_collected(), f.overdue(), f.utilization(), f.pipeline()],
        "attention": _attention(
            [
                f.approvals(),
                f.burns_over("retainer"),
                f.burns_over("project"),
                f.einvoices_rejected(),
                f.clients_overdue(),
            ]
        ),
        "ranking": f.ranking(),
        "capacity": f.capacity(),
    }


def _finance(f: _Figures) -> dict[str, object]:
    return {
        "tiles": [f.revenue(), f.cash_collected(), f.receivables_total(), f.overdue(), f.timesheets_last_week()],
        "attention": _attention(
            [f.einvoices_rejected(), f.timesheets_waiting(), f.expenses_waiting(), f.clients_overdue(), f.approvals()]
        ),
        "ageing": f.ageing(),
    }


def _operations(f: _Figures) -> dict[str, object]:
    return {
        "tiles": [f.utilization(), f.capacity_booked(), f.timesheets_last_week()],
        "attention": _attention(
            [
                f.timesheets_waiting(),
                f.over_allocated(),
                f.approvals(),
                f.burns_over("project"),
                f.burns_over("retainer"),
                f.tasks_overdue(),
            ]
        ),
        "budgets": f.budgets(("project", "retainer")),
        "capacity": f.capacity(),
    }


def _project(f: _Figures) -> dict[str, object]:
    """The projects the person manages (scope P): their money, the work that waits, and their budgets."""
    return {
        "tiles": [f.revenue(), f.margin(), f.tasks_overdue_tile(), f.in_review_tile()],
        "attention": _attention([f.approvals(), f.timesheets_waiting(), f.burns_over("project"), f.client_reviews()]),
        "budgets": f.budgets(("project",)),
        "capacity": f.capacity(),
    }


def _account(f: _Figures) -> dict[str, object]:
    """The clients the person looks after (scope C): what they bring, what they owe and their retainers."""
    return {
        "tiles": [f.revenue(), f.margin(), f.cash_collected(), f.overdue()],
        "attention": _attention([f.burns_over("retainer"), f.clients_overdue(), f.client_reviews(), f.approvals()]),
        "ranking": f.ranking(),
        "budgets": f.budgets(("retainer",)),
    }


def _sales(f: _Figures) -> dict[str, object]:
    """The deals the person may see (their own, their team's or all): won, the win rate, the target and the pipeline."""
    return {
        "tiles": [f.won(), f.win_rate(), f.target(), f.pipeline()],
        "attention": _attention([f.activities_overdue(), f.deals_past_close(), f.approvals()]),
        "stages": f.stages(),
    }


def _people(f: _Figures) -> dict[str, object]:
    return {
        "tiles": [f.headcount(), f.on_leave_today(), f.leave_pending()],
        "attention": _attention([f.approvals()]),
        "away": f.away(),
    }


def _member(f: _Figures) -> dict[str, object]:
    """My work (S-08): one's own tasks, this week's bookings, last week's timesheet and leave left."""
    return {
        "tiles": [f.my_count("overdue"), f.my_count("week"), f.my_booked()],
        "attention": _attention([f.my_timesheet(), f.approvals()]),
        "tasks": f.my_tasks()[:MY_TASKS],
        "leave": f.my_leave(),
    }


BUILDERS: dict[View, Callable[[_Figures], dict[str, object]]] = {
    "sales": _sales,
    "people": _people,
    "member": _member,
    "owner": _owner,
    "finance": _finance,
    "operations": _operations,
    "project": _project,
    "account": _account,
}


class NoHome(Exception):
    """The person may open no home (yet): the interface shows its empty state."""


def home(actor: Actor, view: View | None, start: str, end: str, compare: Compare) -> Home:
    allowed = views(actor)
    if not allowed:
        raise NoHome
    chosen = view if view in allowed else allowed[0]
    current = period(start, end)
    previous = compared(current, compare)
    refreshed = ensure_built()
    parts = BUILDERS[chosen](_Figures(actor, current, previous))
    return Home(chosen, allowed, current, previous, refreshed.refreshed_at, **parts)  # type: ignore[arg-type]
