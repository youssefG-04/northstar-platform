"""S1.11 part 4: the built-in automations (FR-AUT-01). They notify the person who can act, change nothing, speak once
per subject and period, and each can be turned off."""

import uuid
from datetime import date, datetime, time, timedelta
from typing import Any

import pytest
from django.core import mail
from django.utils import timezone

from contexts.automations.application import automations
from contexts.automations.domain import rules
from contexts.billing.models import Invoice
from contexts.commercial.models import Agreement, AgreementVersion
from contexts.crm.models import Activity, Company, Opportunity
from contexts.delivery.models import Milestone, Project, Risk, Task
from contexts.iam import directory
from contexts.iam.models import Membership
from contexts.notifications.models import Notification
from contexts.resourcing.application.bookings import week_start
from contexts.resourcing.models import Timesheet
from kernel import schedule
from kernel.events import dispatch_event
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world
from tests.test_delivery import as_owner, client_of, owner
from tests.test_notifications import event

pytestmark = pytest.mark.django_db
TODAY = date(2027, 3, 10)  # a Wednesday


@pytest.fixture
def world() -> World:
    return build_world("Automations")


def heard(world: World, kind: str) -> list[tuple[uuid.UUID, dict[str, Any]]]:
    with tenant_context(world.organization_id):
        rows = Notification.objects.filter(kind=kind).order_by("created_at", "recipient_id")
        return [(n.recipient_id, n.params) for n in rows]


def run(world: World, key: str, today: date = TODAY) -> int:
    with tenant_context(world.organization_id):
        return automations.run(key, today)


def switch(world: World, key: str, on: bool) -> None:
    with as_owner(world) as actor:
        automations.switch(actor, key, on)


# the rules --------------------------------------------------------------------------------------------------------


def test_deadline_risk_counts_what_is_late_and_only_medium_or_high_speaks() -> None:
    def risk(days: int = 30, **late: int) -> rules.Risk | None:
        counts = {"overdue_tasks": 0, "late_milestones": 0, "high_risks": 0, "open_tasks": 1} | late
        return rules.deadline_risk(today=TODAY, due_date=TODAY + timedelta(days=days), **counts)

    assert risk(overdue_tasks=1) is None  # 10 points
    assert risk(overdue_tasks=1, high_risks=1) == rules.Risk("medium", 18)
    assert risk(overdue_tasks=9) == rules.Risk("high", 40)  # late tasks count at most 40
    assert risk(days=-1) == rules.Risk("medium", 30)  # its own due date passed with work open
    assert risk(days=-1, open_tasks=0) is None  # nothing left to do: no risk
    assert risk(late_milestones=2, overdue_tasks=3) == rules.Risk("high", 46)


def test_an_unpaid_invoice_is_raised_again_at_each_stage() -> None:
    due = date(2027, 1, 1)
    assert rules.late_stage(due, due) is None
    assert [rules.late_stage(due, due + timedelta(days=d)) for d in (1, 14, 15, 59, 60, 200)] == [1, 1, 15, 30, 60, 90]
    assert rules.week_of(date(2027, 1, 1)) == "2026-W53"


def test_each_daily_automation_is_its_own_job() -> None:
    assert {f"automations.{k}" for k in automations.DAILY} <= set(schedule.jobs())
    assert set(automations.DAILY) == set(rules.KEYS) - {rules.BUDGET_THRESHOLDS}  # that one follows analytics


# deadline risk ----------------------------------------------------------------------------------------------------


def late(project_id: uuid.UUID) -> int:
    """Every task of the project open and two days late (assigned ones taken up, the others left in backlog)."""
    Task.objects.filter(project_id=project_id, assignee__isnull=False).update(status="to_do")
    Task.objects.filter(project_id=project_id, assignee__isnull=True).update(status="backlog")
    return Task.objects.filter(project_id=project_id).update(due_date=TODAY - timedelta(days=2))


def test_a_project_at_risk_tells_its_manager_once_a_week_and_again_when_it_gets_worse(world: World) -> None:
    with tenant_context(world.organization_id):
        Project.objects.filter(id=world.project_id).update(status="active", due_date=TODAY + timedelta(days=20))
        tasks = late(world.project_id)
        Milestone.objects.filter(project_id=world.project_id).update(done=False, due_date=TODAY + timedelta(days=9))
        Risk.objects.filter(id=world.risk_id).update(severity="high", closed=False)
    mail.outbox.clear()

    assert tasks in (2, 3)  # under 40 points with the high risk: medium
    assert run(world, rules.DEADLINE_RISK) == 1
    assert run(world, rules.DEADLINE_RISK) == 0  # the same day again
    assert run(world, rules.DEADLINE_RISK, TODAY + timedelta(days=1)) == 0  # the same week
    [(manager, params)] = heard(world, "automations.deadline_risk")
    assert manager == world.owner_membership_id
    assert (params["level"], params["overdue_tasks"], params["high_risks"]) == ("medium", tasks, 1)
    assert len(mail.outbox) == 1
    assert mail.outbox[0].subject.startswith("Medium deadline risk")

    with tenant_context(world.organization_id):
        Milestone.objects.filter(id=world.milestone_id).update(done=False, due_date=TODAY - timedelta(days=1))
        Project.objects.filter(id=world.project_id).update(due_date=TODAY - timedelta(days=1))
    assert run(world, rules.DEADLINE_RISK, TODAY + timedelta(days=1)) == 1  # high now: said in the same week
    assert run(world, rules.DEADLINE_RISK, TODAY + timedelta(days=7)) == 1  # still high a week later
    assert [p["level"] for _, p in heard(world, "automations.deadline_risk")] == ["medium", "high", "high"]
    with tenant_context(world.organization_id):
        assert Task.objects.filter(project_id=world.project_id, due_date=TODAY - timedelta(days=2)).count() == tasks


def test_a_project_on_hold_or_on_track_says_nothing(world: World) -> None:
    with tenant_context(world.organization_id):
        late(world.project_id)
        Project.objects.filter(id=world.project_id).update(status="on_hold", due_date=TODAY - timedelta(days=1))
    assert run(world, rules.DEADLINE_RISK) == 0
    with tenant_context(world.organization_id):
        Project.objects.filter(id=world.project_id).update(status="active", due_date=TODAY + timedelta(days=30))
        Task.objects.filter(project_id=world.project_id).update(due_date=TODAY + timedelta(days=3))
        Risk.objects.filter(project_id=world.project_id).update(closed=True)
        Milestone.objects.filter(project_id=world.project_id).update(done=True)
    assert run(world, rules.DEADLINE_RISK) == 0


# timesheets -------------------------------------------------------------------------------------------------------


def test_a_missing_timesheet_reminds_its_person_once(world: World) -> None:
    with tenant_context(world.organization_id):
        sheet = Timesheet.objects.get(id=world.timesheet_id)
        today = sheet.week_start + timedelta(days=8)  # the week after the world's timesheet
        assert week_start(today) - timedelta(days=7) == sheet.week_start
        Timesheet.objects.filter(id=sheet.id).update(status="submitted")
    assert world.member_membership_id not in {m for m, _ in heard(world, "automations.timesheet_reminder")}
    run(world, rules.TIMESHEET_REMINDERS, today)
    reminded = {m for m, _ in heard(world, "automations.timesheet_reminder")}
    assert world.member_membership_id not in reminded  # handed in

    with tenant_context(world.organization_id):
        Timesheet.objects.filter(id=sheet.id).update(status="open")  # recalled
    assert run(world, rules.TIMESHEET_REMINDERS, today) == 1
    assert run(world, rules.TIMESHEET_REMINDERS, today + timedelta(days=1)) == 0
    after = dict(heard(world, "automations.timesheet_reminder"))
    assert after[world.member_membership_id] == {"week": sheet.week_start.isoformat()}


# overdue invoices -------------------------------------------------------------------------------------------------


def test_an_unpaid_invoice_tells_its_issuer_and_the_account_manager_at_each_stage(world: World) -> None:
    with tenant_context(world.organization_id):
        invoice = Invoice.objects.get(id=world.issued_invoice_id)  # issued by the Owner; 50.00 still owed
        Company.objects.filter(id=invoice.company_id).update(account_manager_id=world.co_owner_membership_id)
    due = invoice.due_date
    assert due is not None

    assert run(world, rules.OVERDUE_INVOICES, due) == 0  # due today: not late yet
    assert run(world, rules.OVERDUE_INVOICES, due + timedelta(days=16)) == 2
    assert run(world, rules.OVERDUE_INVOICES, due + timedelta(days=21)) == 0  # still the 15-day stage
    sent = heard(world, "automations.invoice_overdue")
    assert invoice.issued_by_id == world.owner_membership_id
    assert {m for m, _ in sent} == {world.owner_membership_id, world.co_owner_membership_id}
    assert (sent[0][1]["amount"], sent[0][1]["currency"], sent[0][1]["days_late"]) == ("50.00", "EGP", 16)
    assert run(world, rules.OVERDUE_INVOICES, due + timedelta(days=30)) == 2  # the 30-day stage


def test_an_invoice_whose_people_are_gone_goes_to_finance(world: World) -> None:
    with tenant_context(world.organization_id):
        invoice = Invoice.objects.get(id=world.issued_invoice_id)
        Company.objects.filter(id=invoice.company_id).update(account_manager_id=None)
        assert invoice.issued_by_id is not None
        Membership.objects.filter(id=invoice.issued_by_id).update(status=Membership.Status.LEFT)
        finance = directory.holders_of_permission(automations.PAYMENTS_READ)
    assert invoice.due_date is not None
    run(world, rules.OVERDUE_INVOICES, invoice.due_date + timedelta(days=2))
    assert finance
    assert invoice.issued_by_id not in finance
    assert {m for m, _ in heard(world, "automations.invoice_overdue")} == finance


# renewals ---------------------------------------------------------------------------------------------------------


def test_an_agreement_ending_within_its_notice_tells_its_owner_once_per_end_date(world: World) -> None:
    end = TODAY + timedelta(days=20)
    with tenant_context(world.organization_id):
        agreement = Agreement.objects.get(id=world.agreement_id)
        Agreement.objects.filter(id=agreement.id).update(status="active", owner_id=world.owner_membership_id)
        AgreementVersion.objects.filter(agreement=agreement).update(end_date=end, renewal_notice_days=30)
        Company.objects.filter(id=agreement.company_id).update(account_manager_id=world.co_owner_membership_id)
    assert run(world, rules.RENEWAL_REMINDERS) == 2
    assert run(world, rules.RENEWAL_REMINDERS, TODAY + timedelta(days=3)) == 0
    sent = heard(world, "automations.renewal_due")
    assert {m for m, _ in sent} == {world.owner_membership_id, world.co_owner_membership_id}
    assert sent[0][1]["end_date"] == end.isoformat()

    with tenant_context(world.organization_id):
        AgreementVersion.objects.filter(agreement=agreement).update(end_date=end + timedelta(days=5))
    assert run(world, rules.RENEWAL_REMINDERS, TODAY + timedelta(days=3)) == 2  # a new end date is news


# stale deals ------------------------------------------------------------------------------------------------------


def at(day: date) -> datetime:
    return timezone.make_aware(datetime.combine(day, time(9)))


def others_fresh(world: World) -> None:
    """The world's other open deals were worked on today, so only the one under test can be stale."""
    Opportunity.objects.exclude(id=world.opportunity_id).update(expected_close=None, updated_at=at(TODAY))


def test_a_deal_past_its_close_date_or_left_alone_tells_its_owner(world: World) -> None:
    long_ago = at(date(2027, 1, 4))
    with tenant_context(world.organization_id):
        deal = Opportunity.objects.get(id=world.opportunity_id)
        others_fresh(world)
        assert deal.stage.outcome == "open"
        Opportunity.objects.filter(id=deal.id).update(expected_close=TODAY - timedelta(days=1), updated_at=long_ago)
        Activity.objects.filter(opportunity_id=deal.id).update(created_at=long_ago, done_at=None)

    assert run(world, rules.STALE_DEALS) == 1
    [(person, params)] = heard(world, "automations.deal_stale")
    assert (person, params["reason"], params["since"]) == (deal.owner_id, "past_close", "2027-03-09")

    with tenant_context(world.organization_id):
        Opportunity.objects.filter(id=deal.id).update(expected_close=None)
    assert run(world, rules.STALE_DEALS) == 1  # quiet since January
    assert run(world, rules.STALE_DEALS, TODAY + timedelta(days=7)) == 0  # the same quiet spell
    assert heard(world, "automations.deal_stale")[-1][1]["reason"] == "quiet"

    with tenant_context(world.organization_id):
        Opportunity.objects.filter(id=deal.id).update(updated_at=at(TODAY))
    assert run(world, rules.STALE_DEALS) == 0  # touched: not stale


# turning them off -------------------------------------------------------------------------------------------------


def test_an_automation_turned_off_says_nothing_and_the_change_is_audited(world: World) -> None:
    with tenant_context(world.organization_id):
        others_fresh(world)
        Opportunity.objects.filter(id=world.opportunity_id).update(expected_close=TODAY - timedelta(days=1))
    switch(world, rules.STALE_DEALS, False)
    assert run(world, rules.STALE_DEALS) == 0
    switch(world, rules.STALE_DEALS, True)
    assert run(world, rules.STALE_DEALS) == 1
    with tenant_context(world.organization_id):
        changes = AuditEvent.objects.filter(action="automations.switched", target_id=rules.STALE_DEALS)
        assert [e.changes["enabled"] for e in changes.order_by("occurred_at")] == [False, True]


def test_the_budget_alert_follows_its_switch(world: World) -> None:
    payload = {"kind": "project", "subject_id": str(world.project_id), "number": "P-1", "name": "Launch",
               "threshold": 80, "used_hours": 8.0, "budget_hours": 10.0,
               "recipients": [str(world.owner_membership_id)], "link": f"/projects/{world.project_id}"}  # fmt: skip
    switch(world, rules.BUDGET_THRESHOLDS, False)
    dispatch_event.apply(args=[event(world, "analytics.burn_threshold", payload)])
    assert heard(world, "analytics.burn_threshold") == []
    switch(world, rules.BUDGET_THRESHOLDS, True)
    dispatch_event.apply(args=[event(world, "analytics.burn_threshold", payload)])
    assert [m for m, _ in heard(world, "analytics.burn_threshold")] == [world.owner_membership_id]


def test_settings_list_every_automation_and_only_settings_managers_change_them(world: World) -> None:
    client = owner(world)
    listed = client.get("/api/v1/automations")
    assert listed.status_code == 200
    assert [(a["key"], a["enabled"]) for a in listed.json()] == [(k, True) for k in rules.KEYS]

    changed = client.put("/api/v1/automations/timesheet_reminders", {"enabled": False},
                         content_type="application/json")  # fmt: skip
    assert changed.status_code == 200, changed.content
    assert (changed.json()["enabled"], bool(changed.json()["changed_by"])) == (False, True)
    assert (
        client.put("/api/v1/automations/nothing", {"enabled": False}, content_type="application/json").status_code
        == 422
    )

    member = client_of(world, world.member_membership_id)
    assert member.get("/api/v1/automations").status_code == 403
    assert member.put("/api/v1/automations/stale_deals", {"enabled": False},
                      content_type="application/json").status_code == 403  # fmt: skip
