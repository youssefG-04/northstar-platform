"""Running the built-in automations and turning them off (S1.11 part 4; FR-AUT-01).

- **Daily, per organization** (kernel/schedule.py): each automation is its own job, so one that fails is retried
  alone. They read other contexts only through their public functions, as the system, and change nothing there.
- **Once per subject and period:** a notification's event id is derived from the automation's key (contexts/
  automations/domain/rules.py), and the notifications context stores and e-mails each (person, event) once.
- **The person who can act hears it:** the project's manager, the person whose timesheet is missing, the invoice's
  issuer and the client's account manager, the agreement's owner and the account manager, the deal's owner.
- **Off and on again** by whoever manages the organization's settings; audited.
"""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from contexts.billing.application import payments as billing
from contexts.commercial.application import agreements as commercial
from contexts.crm.application import companies as crm
from contexts.crm.application import opportunities as deals
from contexts.delivery.application import facts as delivery
from contexts.finance.domain.fx import minor_digits
from contexts.iam import directory
from contexts.iam.policy import Actor
from contexts.notifications.services import notify
from contexts.people.application import schedule as people_schedule
from contexts.resourcing.application import bookings
from contexts.resourcing.application import time as timesheets
from kernel import audit, clock
from kernel.problems import Problem

from ..domain import rules
from ..infrastructure.models import Switch

NAMESPACE = uuid.UUID("6f1d3c52-8a4e-4b8e-9a51-2f0c7d4e9b10")  # fixed: the same key always gives the same event id
PAYMENTS_READ = "finance.payments:read"


# turning them off -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class AutomationView:
    key: str
    enabled: bool
    changed_by: str
    changed_at: str


def enabled(key: str) -> bool:
    row = Switch.objects.filter(key=key).first()
    return row is None or row.enabled


def automations() -> list[AutomationView]:
    rows = {s.key: s for s in Switch.objects.all()}
    people = directory.members(s.changed_by_id for s in rows.values())
    return [
        AutomationView(
            key, key not in rows or rows[key].enabled,
            people[rows[key].changed_by_id].name if key in rows and rows[key].changed_by_id in people else "",
            rows[key].changed_at.isoformat() if key in rows else "",
        )
        for key in rules.KEYS
    ]  # fmt: skip


def switch(actor: Actor, key: str, on: bool) -> AutomationView:
    if key not in rules.KEYS:
        raise Problem("not_found")
    Switch.objects.update_or_create(
        key=key, defaults={"enabled": on, "changed_by_id": actor.membership_id, "changed_at": clock.now()}
    )
    audit.record("automations.switched", "automation", key, {"enabled": on}, actor_id=actor.identity_id)
    return next(v for v in automations() if v.key == key)


# speaking once ----------------------------------------------------------------------------------------------------


def _send(recipients: Iterable[uuid.UUID | None], kind: str, params: Mapping[str, Any], *, key: str, link: str) -> int:
    people = [r for r in dict.fromkeys(recipients) if r is not None]
    if not people:
        return 0
    return notify(people, kind, params, event_id=uuid.uuid5(NAMESPACE, key), link=link)


def _amount(minor: int, currency: str) -> str:
    digits = minor_digits(currency)
    return f"{Decimal(minor).scaleb(-digits):,.{digits}f}"


# the automations --------------------------------------------------------------------------------------------------


def deadline_risk(today: date) -> int:
    """Weekly while a project is at risk, and again in the week its risk rises from medium to high."""
    sent = 0
    for p in delivery.deadline_signals(today):
        risk = rules.deadline_risk(
            today=today, due_date=p.due_date, open_tasks=p.open_tasks, overdue_tasks=p.overdue_tasks,
            late_milestones=p.late_milestones, high_risks=p.high_risks,
        )  # fmt: skip
        if risk is None:
            continue
        params = {
            "number": p.number, "name": p.name, "level": risk.level, "overdue_tasks": p.overdue_tasks,
            "late_milestones": p.late_milestones, "high_risks": p.high_risks,
            "past_due": p.due_date < today and p.open_tasks > 0, "due_date": p.due_date.isoformat(),
        }  # fmt: skip
        key = f"{rules.DEADLINE_RISK}:{p.id}:{rules.week_of(today)}:{risk.level}"
        sent += _send([p.manager_id], "automations.deadline_risk", params, key=key, link=f"/projects/{p.id}")
    return sent


def timesheet_reminders(today: date) -> int:
    """Last week's timesheet, to each person expected to work that week who has not handed it in; once a week."""
    week = bookings.week_start(today) - timedelta(days=7)
    capacity = people_schedule.weekly_capacity(directory.active_workers(), [(week, week + timedelta(days=6))])
    expected = {m for m, cells in capacity.items() if cells and cells[0].minutes > 0}
    missing = expected - timesheets.handed_in(week, expected)
    sent = 0
    for person in sorted(missing):
        key = f"{rules.TIMESHEET_REMINDERS}:{person}:{week.isoformat()}"
        sent += _send([person], "automations.timesheet_reminder", {"week": week.isoformat()}, key=key,
                      link=f"/time?date={week.isoformat()}")  # fmt: skip
    return sent


def overdue_invoices(today: date) -> int:
    """An unpaid invoice 1, 15, 30, 60 and 90 days past due, to its issuer and the client's account manager (finance
    when neither is here any more)."""
    invoices = billing.overdue_invoices(today)
    managers = crm.account_managers(i.company_id for i in invoices)
    names = crm.company_names(i.company_id for i in invoices)
    finance: set[uuid.UUID] | None = None
    sent = 0
    for i in invoices:
        stage = rules.late_stage(i.due_date, today)
        if stage is None:
            continue
        people = directory.active_staff(r for r in (i.issued_by_id, managers.get(i.company_id)) if r)
        if not people:
            finance = directory.holders_of_permission(PAYMENTS_READ) if finance is None else finance
            people = finance
        en, ar = names.get(i.company_id, ("", ""))
        params = {
            "number": i.number, "company_en": en, "company_ar": ar or en, "amount": _amount(i.owed_minor, i.currency),
            "currency": i.currency, "due_date": i.due_date.isoformat(), "days_late": (today - i.due_date).days,
        }  # fmt: skip
        key = f"{rules.OVERDUE_INVOICES}:{i.id}:{stage}"
        sent += _send(sorted(people), "automations.invoice_overdue", params, key=key, link=f"/invoices/{i.id}")
    return sent


def renewal_reminders(today: date) -> int:
    """Once per agreement and end date, when the end comes within its notice period: its owner and the client's
    account manager."""
    due = commercial.renewals_due(today)
    managers = crm.account_managers(a.company_id for a in due)
    sent = 0
    for a in due:
        params = {"number": a.number, "name": a.name, "end_date": a.end_date.isoformat(), "auto_renew": a.auto_renew}
        key = f"{rules.RENEWAL_REMINDERS}:{a.id}:{a.end_date.isoformat()}"
        sent += _send([a.owner_id, managers.get(a.company_id)], "automations.renewal_due", params, key=key,
                      link=f"/agreements/{a.id}")  # fmt: skip
    return sent


def stale_deals(today: date) -> int:
    """To the deal's owner: once per expected close date that passed, or once per quiet spell of 14 days (any change
    or activity starts a new one)."""
    stale = deals.stale_deals(today, rules.QUIET_DAYS)
    names = crm.company_names(d.company_id for d in stale)
    sent = 0
    for d in stale:
        past = d.expected_close is not None and d.expected_close < today
        since = d.expected_close if past and d.expected_close else d.last_touched
        en, ar = names.get(d.company_id, ("", ""))
        params = {
            "name": d.name, "company_en": en, "company_ar": ar or en, "reason": "past_close" if past else "quiet",
            "since": since.isoformat(), "days": (today - since).days,
        }  # fmt: skip
        key = f"{rules.STALE_DEALS}:{d.id}:{'past_close' if past else 'quiet'}:{since.isoformat()}"
        sent += _send([d.owner_id], "automations.deal_stale", params, key=key, link=f"/opportunities/{d.id}")
    return sent


DAILY = {
    rules.DEADLINE_RISK: deadline_risk,
    rules.TIMESHEET_REMINDERS: timesheet_reminders,
    rules.OVERDUE_INVOICES: overdue_invoices,
    rules.RENEWAL_REMINDERS: renewal_reminders,
    rules.STALE_DEALS: stale_deals,
}


def run(key: str, today: date) -> int:
    """One daily automation for the current organization; nothing when it is turned off."""
    return DAILY[key](today) if enabled(key) else 0
