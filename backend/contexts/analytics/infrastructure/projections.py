"""Rebuilding the read models from the source records (ADR-0017, ADR-0041).

A rebuild replaces the tenant's rows in one transaction, so readers see the old figures or the new ones, never a mix.
It joins across contexts only here, in reading: the read model is where ADR-0017 allows it. Money is converted to EGP
row by row with the finance rules (the invoice's own rate when its base currency is EGP, otherwise the recorded rate
on or before the day), so analytics rounds exactly as billing does.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from django.db import connection, transaction

from contexts.billing.domain.periods import Period, periods
from contexts.billing.domain.retainers import usage
from contexts.commercial.application import billing as commercial
from contexts.finance.application import fx as finance_fx
from contexts.finance.domain.fx import convert
from contexts.iam import directory
from contexts.org.application import queries as org
from contexts.people.application import schedule as people_schedule
from contexts.resourcing.application import billing as time_billing
from contexts.resourcing.application.bookings import week_start
from kernel import clock

from .models import AgreementMonth, Burn, PersonWeek, ProjectMonth, Refresh

REPORTING = "EGP"  # standard costs are kept in EGP (S1.5a decision 5)
FUTURE_WEEKS = 12  # capacity ahead, for planning


def _rows(sql: str, params: Sequence[Any] = ()) -> list[tuple[Any, ...]]:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        return list(cursor.fetchall())


def _month(day: date) -> date:
    return day.replace(day=1)


class _Money:
    """EGP conversion with rates looked up once per currency and day."""

    def __init__(self) -> None:
        self._rates: dict[tuple[str, date], Decimal | None] = {}

    def egp(self, amount: int, currency: str, on: date, base: str = "", rate: Decimal | None = None) -> int | None:
        if currency == REPORTING:
            return amount
        if base == REPORTING and rate is not None:
            return convert(amount, currency, REPORTING, rate)
        key = (currency, on)
        if key not in self._rates:
            found = finance_fx.rate_for(currency, REPORTING, on)
            self._rates[key] = found.rate if found else None
        known = self._rates[key]
        return None if known is None else convert(amount, currency, REPORTING, known)


@dataclass
class _ProjectMonth:
    logged: int = 0
    billable: int = 0
    approved: int = 0
    uncosted: int = 0
    cost: int = 0
    fee: int = 0
    fee_unconverted: int = 0
    expense: int = 0
    expense_unconverted: int = 0
    media: int = 0
    media_unconverted: int = 0


TIME_SQL = """
SELECT e.project_id, date_trunc('month', e.date)::date,
       sum(e.minutes),
       sum(e.minutes) FILTER (WHERE e.billable),
       coalesce(sum(e.minutes) FILTER (WHERE s.status = 'approved'), 0),
       coalesce(sum(e.minutes) FILTER (WHERE s.status = 'approved' AND e.cost_minor_per_hour IS NULL), 0),
       coalesce(sum(e.minutes * e.cost_minor_per_hour) FILTER (WHERE s.status = 'approved'), 0)
FROM resourcing_timeentry e
JOIN resourcing_timesheet s ON s.id = e.timesheet_id AND s.organization_id = e.organization_id
WHERE e.project_id IS NOT NULL AND s.status <> 'rejected'
GROUP BY 1, 2
"""

# Fees: issued invoices, before tax; expense lines pass costs through to the client and are not fees.
FEE_SQL = """
SELECT l.project_id, i.agreement_id, i.company_id, i.issue_date, i.currency, i.base_currency, i.fx_rate, l.net_minor
FROM billing_invoiceline l
JOIN billing_invoice i ON i.id = l.invoice_id AND i.organization_id = l.organization_id
WHERE i.status = 'issued' AND l.kind <> 'expense'
UNION ALL
SELECT l.project_id, i.agreement_id, i.company_id, n.issue_date, i.currency, i.base_currency, i.fx_rate, -c.net_minor
FROM billing_creditline c
JOIN billing_creditnote n ON n.id = c.credit_note_id AND n.organization_id = c.organization_id
JOIN billing_invoiceline l ON l.id = c.invoice_line_id AND l.organization_id = c.organization_id
JOIN billing_invoice i ON i.id = n.invoice_id AND i.organization_id = n.organization_id
WHERE l.kind <> 'expense'
"""

# Direct costs: approved expenses on a project that the client does not pay back (rebilled ones pass through).
EXPENSE_SQL = """
SELECT project_id, spent_on, currency, amount_minor FROM expenses_expense
WHERE status = 'approved' AND project_id IS NOT NULL AND NOT rebill
"""

# L-16: the client's media budget is never agency revenue; it is shown on its own.
MEDIA_SQL = """
SELECT project_id, start_date, currency, media_budget_minor FROM delivery_campaign
WHERE project_id IS NOT NULL AND media_budget_minor > 0
"""

PROJECT_SQL = "SELECT id, company_id, agreement_id FROM delivery_project"


def _project_months(money: _Money) -> tuple[list[ProjectMonth], list[AgreementMonth]]:
    projects = {pid: (company, agreement) for pid, company, agreement in _rows(PROJECT_SQL)}
    funded: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for pid, (_, agreement) in projects.items():
        if agreement:
            funded[agreement].append(pid)
    months: dict[tuple[uuid.UUID, date], _ProjectMonth] = defaultdict(_ProjectMonth)
    for pid, month, logged, billable, approved, uncosted, cost_x60 in _rows(TIME_SQL):
        row = months[pid, month]
        row.logged, row.billable, row.approved, row.uncosted = logged, billable or 0, approved, uncosted
        row.cost = int((Decimal(cost_x60) / 60).quantize(Decimal(1), rounding="ROUND_HALF_UP"))

    agreement_fees: dict[tuple[uuid.UUID, date], list[int]] = defaultdict(lambda: [0, 0])
    agreement_company: dict[uuid.UUID, uuid.UUID] = {}
    for pid, agreement, company, issued, currency, base, rate, net in _rows(FEE_SQL):
        value = money.egp(net, currency, issued, base, rate)
        owner = pid or (funded[agreement][0] if len(funded.get(agreement, [])) == 1 else None)
        if owner:
            row = months[owner, _month(issued)]
            if value is None:
                row.fee_unconverted += 1
            else:
                row.fee += value
            continue
        fees = agreement_fees[agreement, _month(issued)]
        agreement_company[agreement] = company
        if value is None:
            fees[1] += 1
        else:
            fees[0] += value

    for pid, day, currency, amount in _rows(EXPENSE_SQL):
        value = money.egp(amount, currency, day)
        row = months[pid, _month(day)]
        if value is None:
            row.expense_unconverted += 1
        else:
            row.expense += value
    for pid, day, currency, amount in _rows(MEDIA_SQL):
        value = money.egp(amount, currency, day)
        row = months[pid, _month(day)]
        if value is None:
            row.media_unconverted += 1
        else:
            row.media += value

    project_rows = [
        ProjectMonth(
            project_id=pid, month=month, company_id=projects.get(pid, (None, None))[0],
            agreement_id=projects.get(pid, (None, None))[1], logged_minutes=r.logged, billable_minutes=r.billable,
            approved_minutes=r.approved, uncosted_minutes=r.uncosted, cost_minor=r.cost, fee_minor=r.fee,
            fee_unconverted=r.fee_unconverted, expense_minor=r.expense, expense_unconverted=r.expense_unconverted,
            media_minor=r.media, media_unconverted=r.media_unconverted,
        )
        for (pid, month), r in months.items()
    ]  # fmt: skip
    agreement_rows = [
        AgreementMonth(agreement_id=agreement, month=month, company_id=agreement_company[agreement],
                       projects=len(funded.get(agreement, [])), fee_minor=fee, fee_unconverted=unconverted)
        for (agreement, month), (fee, unconverted) in agreement_fees.items()
    ]  # fmt: skip
    return project_rows, agreement_rows


# people -----------------------------------------------------------------------------------------------------------

PERSON_TIME_SQL = """
SELECT s.membership_id, s.week_start, sum(e.minutes), coalesce(sum(e.minutes) FILTER (WHERE e.billable), 0)
FROM resourcing_timeentry e
JOIN resourcing_timesheet s ON s.id = e.timesheet_id AND s.organization_id = e.organization_id
WHERE s.status <> 'rejected'
GROUP BY 1, 2
"""
BOOKED_SQL = """
SELECT membership_id, week_start, sum(minutes) FROM resourcing_booking
WHERE membership_id IS NOT NULL AND confidence = 'confirmed'
GROUP BY 1, 2
"""


def _person_weeks(today: date) -> list[PersonWeek]:
    logged = {(m, w): (minutes, billable) for m, w, minutes, billable in _rows(PERSON_TIME_SQL)}
    booked = {(m, w): minutes for m, w, minutes in _rows(BOOKED_SQL)}
    current = week_start(today)
    ahead = {current + timedelta(days=7 * i) for i in range(FUTURE_WEEKS + 1)}
    starts = sorted({w for _, w in logged} | {w for _, w in booked} | ahead)
    people = directory.active_workers() | {m for m, _ in logged} | {m for m, _ in booked}
    if not people:
        return []
    # Each person's own week grid: past weeks as their timesheets had them, the rest from the work week.
    first = starts[0]
    weeks: list[tuple[date, date]] = []
    day = week_start(first)
    while day <= starts[-1]:
        weeks.append((day, day + timedelta(days=6)))
        day = week_start(day + timedelta(days=7))
    known = {w for w, _ in weeks}
    weeks += [(w, w + timedelta(days=6)) for w in starts if w not in known]
    weeks.sort()
    capacity = people_schedule.weekly_capacity(people, weeks)
    homes = org.home_units(people)
    rows = []
    for m in people:
        cells = capacity.get(m, [])
        for i, (start, _) in enumerate(weeks):
            cap = cells[i] if i < len(cells) else None
            minutes, billable = logged.get((m, start), (0, 0))
            planned = booked.get((m, start), 0)
            if not (minutes or planned or (cap and cap.minutes) or start >= current):
                continue  # before the person worked here, and nothing recorded
            rows.append(
                PersonWeek(
                    membership_id=m, week_start=start, unit_id=homes.get(m),
                    capacity_minutes=cap.minutes if cap else 0, leave_minutes=cap.leave_minutes if cap else 0,
                    logged_minutes=minutes, billable_minutes=billable, booked_minutes=planned,
                )
            )  # fmt: skip
    return rows


# burn ----------------------------------------------------------------------------------------------------------------

BUDGET_SQL = """
SELECT p.id, p.company_id, coalesce(sum(b.minutes), 0)
FROM delivery_project p
JOIN delivery_budgetline b ON b.project_id = p.id AND b.organization_id = p.organization_id
WHERE p.status NOT IN ('closed', 'cancelled')
GROUP BY 1, 2
"""
USED_SQL = """
SELECT e.project_id, sum(e.minutes)
FROM resourcing_timeentry e
JOIN resourcing_timesheet s ON s.id = e.timesheet_id AND s.organization_id = e.organization_id
WHERE e.project_id IS NOT NULL AND s.status <> 'rejected'
GROUP BY 1
"""
RETAINER_SQL = "SELECT id FROM commercial_agreement WHERE kind = 'retainer'"


@dataclass(frozen=True)
class BurnFigure:
    kind: str
    subject_id: uuid.UUID
    period_start: date | None
    period_end: date | None
    company_id: uuid.UUID | None
    budget_minutes: int
    used_minutes: int


def _burns(today: date) -> list[BurnFigure]:
    used = dict(_rows(USED_SQL))
    out = [
        BurnFigure("project", pid, None, None, company, int(budget), int(used.get(pid, 0)))
        for pid, company, budget in _rows(BUDGET_SQL)
    ]
    retainers = [a for a in commercial.billable_agreements([r[0] for r in _rows(RETAINER_SQL)]) if a.retainer]
    if not retainers:
        return out
    funded = _rows(
        "SELECT agreement_id, id FROM delivery_project WHERE agreement_id = ANY(%s)", [[a.id for a in retainers]]
    )
    projects: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for agreement, pid in funded:
        projects[agreement].append(pid)
    for a in retainers:
        if a.retainer is not None and (figure := _retainer_burn(a, a.retainer, projects[a.id], today)):
            out.append(figure)
    return out


def _retainer_burn(
    a: commercial.BillableAgreement, terms: commercial.RetainerTerms, project_ids: list[uuid.UUID], today: date
) -> BurnFigure | None:
    """The current period of a retainer: its allowance with what rolled over, and the hours logged against it, with
    billing's own period and rollover rules."""
    if not any(x.hours for x in terms.allowances):
        return None
    rows = list(periods(a.start_date, a.end_date, today))
    if not rows:
        return None
    # Time counts as soon as it is logged, approved or not: the alert should come before the invoice.
    logged = time_billing.worked_time(project_ids, today) + time_billing.waiting_time(project_ids, today)

    def allowance(p: Period) -> Decimal:
        in_force = [x.hours for x in terms.allowances if x.since <= p.end]
        return in_force[-1] if in_force else terms.allowances[0].hours

    def spent(p: Period) -> Decimal:
        return Decimal(sum(e.minutes for e in logged if p.start <= e.date <= p.end)) / 60

    def roll(unused: Decimal) -> Decimal:
        return commercial.rollover(unused, terms.rollover_rule, terms.rollover_cap)

    current = list(usage(rows, allowance, spent, roll))[-1]
    return BurnFigure("retainer", a.id, current.period.start, current.period.end, a.company_id,
                      int(current.available * 60), int(current.used * 60))  # fmt: skip


def _store_burns(figures: Iterable[BurnFigure]) -> list[tuple[Burn, int]]:
    """Keep each burn's announced threshold across rebuilds; return the burns with their previous threshold."""
    existing = {(b.kind, b.subject_id, b.period_start): b for b in Burn.objects.all()}
    seen = set()
    out = []
    for f in figures:
        key = (f.kind, f.subject_id, f.period_start)
        seen.add(key)
        row = existing.get(key) or Burn(kind=f.kind, subject_id=f.subject_id, period_start=f.period_start)
        row.period_end, row.company_id = f.period_end, f.company_id
        row.budget_minutes, row.used_minutes = f.budget_minutes, f.used_minutes
        row.save()
        out.append((row, row.notified_bp))
    stale = [b.id for k, b in existing.items() if k not in seen]
    Burn.objects.filter(id__in=stale).delete()
    return out


# the whole rebuild ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Totals:
    approved_minutes: int
    cost_minor: int
    fee_minor: int

    def as_dict(self) -> dict[str, int]:
        return {"approved_minutes": self.approved_minutes, "cost_minor": self.cost_minor, "fee_minor": self.fee_minor}


def stored_totals() -> Totals:
    project = ProjectMonth.objects.all()
    agreement = AgreementMonth.objects.all()
    return Totals(
        sum(r.approved_minutes for r in project),
        sum(r.cost_minor for r in project),
        sum(r.fee_minor for r in project) + sum(r.fee_minor for r in agreement),
    )


def rebuild(today: date | None = None) -> tuple[Totals, list[tuple[Burn, int]]]:
    """Replace the tenant's read models; return the new totals and the burns with their previous thresholds."""
    day = today or clock.now().date()
    money = _Money()
    with transaction.atomic():
        project_rows, agreement_rows = _project_months(money)
        person_rows = _person_weeks(day)
        ProjectMonth.objects.all().delete()
        AgreementMonth.objects.all().delete()
        PersonWeek.objects.all().delete()
        ProjectMonth.objects.bulk_create(project_rows, batch_size=1000)
        AgreementMonth.objects.bulk_create(agreement_rows, batch_size=1000)
        PersonWeek.objects.bulk_create(person_rows, batch_size=1000)
        burns = _store_burns(_burns(day))
        refresh = Refresh.objects.first() or Refresh()
        refresh.refreshed_at = clock.now()
        refresh.save()
    return stored_totals(), burns
