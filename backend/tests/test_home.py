"""S1.10b: role homes (FR-ANA-05; S-03 owner, S-09 finance). Which homes a person may open follows their permissions;
every figure is the same as the report it comes from, restricted when the person may not see it, and unavailable with
its reasons rather than zero (L-15, N-17)."""

import dataclasses
import uuid
from datetime import date, timedelta
from typing import Any

import pytest

from contexts.analytics.application import home, refresh, reports
from contexts.analytics.domain import figures
from contexts.billing.application import payments
from contexts.delivery.models import Project, Task
from contexts.iam import directory
from contexts.iam.models import Membership
from contexts.iam.policy import load_actor
from contexts.people.application import schedule as people_schedule
from contexts.people.application.schedule import WeekCapacity
from contexts.resourcing.application.bookings import week_start
from contexts.resourcing.models import Timesheet
from kernel import clock
from kernel.tenancy import tenant_context
from tests.support import World, build_world
from tests.test_analytics import approve_time, billed_fees, this_month
from tests.test_delivery import lead, member, owner, person, send
from tests.test_einvoices import register

pytestmark = pytest.mark.django_db


@pytest.fixture
def world() -> World:
    return build_world("Home")


def actor_of(world: World, membership_id: uuid.UUID) -> Any:
    return load_actor(Membership.objects.get(id=membership_id), mfa_enabled=True)


def views_of(world: World, role: str) -> list[str]:
    _, membership_id = person(world, role)
    with tenant_context(world.organization_id):
        return list[str](home.views(actor_of(world, membership_id)))


def tiles(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {t["key"]: t for t in body["tiles"]}


# who opens which home ---------------------------------------------------------------------------------------------


def test_built_in_roles_open_their_own_home_first(world: World) -> None:
    with tenant_context(world.organization_id):
        owner_views = home.views(actor_of(world, world.owner_membership_id))
    assert owner_views == ["owner", "finance", "operations", "people", "sales", "project", "member"]
    assert views_of(world, "finance_manager") == ["finance", "owner", "member"]
    assert views_of(world, "finance_staff") == ["finance", "owner", "member"]
    assert views_of(world, "operations_manager")[0] == "operations"
    assert views_of(world, "project_manager") == ["project", "member"]
    assert views_of(world, "account_manager") == ["account", "sales", "project", "member"]  # their clients' deals
    assert views_of(world, "hr_manager")[0] == "people"
    assert views_of(world, "sales_rep") == ["sales", "member"]
    assert views_of(world, "team_member") == ["member"]  # My work (S-08)


def test_a_home_one_may_not_open_falls_back_to_ones_own(world: World) -> None:
    client, _ = person(world, "finance_manager")
    assert client.get("/api/v1/home?view=owner").json()["view"] == "owner"  # allowed: agency-wide cost
    assert client.get("/api/v1/home").json()["view"] == "finance"
    rep, _ = person(world, "sales_rep")
    body = rep.get("/api/v1/home?view=owner").json()
    assert (body["view"], body["views"]) == ("sales", ["sales", "member"])
    # Someone with no staff permissions and not on the staff (a client user, say) has no home.
    with tenant_context(world.organization_id):
        nobody = dataclasses.replace(actor_of(world, world.member_membership_id), member_type="client", grants={},
                                     roles=frozenset())  # fmt: skip
        assert home.views(nobody) == []
        with pytest.raises(home.NoHome):
            home.home(nobody, None, this_month(), this_month(), "previous")


# periods -------------------------------------------------------------------------------------------------------------


def test_periods_are_whole_months_compared_with_the_months_before_or_a_year_earlier() -> None:
    q4 = home.period("2026-10", "2026-12")
    assert (q4.start, q4.end, q4.months) == (date(2026, 10, 1), date(2026, 12, 31), 3)
    assert home.compared(q4, "previous") == home.Period(date(2026, 7, 1), date(2026, 9, 30))
    assert home.compared(q4, "year") == home.Period(date(2025, 10, 1), date(2025, 12, 31))
    assert home.compared(q4, "none") is None
    feb = home.period("2028-02", "2028-02")
    assert feb.end == date(2028, 2, 29)
    assert home.compared(feb, "previous") == home.Period(date(2028, 1, 1), date(2028, 1, 31))
    assert home.compared(home.period("2026-01", "2026-01"), "previous") == home.Period(date(2025, 12, 1),
                                                                                        date(2025, 12, 31))  # fmt: skip


# the owner's home (S-03) -------------------------------------------------------------------------------------------


def test_owner_home_figures_are_the_reports_figures(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        refresh.refresh()
        fees = billed_fees()
        actor = actor_of(world, world.owner_membership_id)
        total = reports.profitability(actor, "client", this_month(), this_month()).total
        company_id = Project.objects.get(id=world.project_id).company_id
    body = owner(world).get("/api/v1/home").json()
    assert body["view"] == "owner"
    assert body["currency"] == "EGP"
    found = tiles(body)
    assert list(found) == ["revenue", "margin", "cash_collected", "overdue", "utilization", "pipeline"]
    assert found["revenue"]["current"] == {"value": fees, "reasons": []}
    assert found["margin"]["current"]["value"] == total.margin_bp.value if total.margin_bp else None
    # Last month had nothing billed: a known zero for revenue, and no margin without revenue (never 0%).
    assert found["revenue"]["previous"] == {"value": 0, "reasons": []}
    assert found["margin"]["previous"] == {"value": None, "reasons": ["no_revenue"]}
    # What clients owe and the pipeline are figures of today: no comparison.
    for key in ("overdue", "pipeline"):
        assert found[key]["as_of_today"]
        assert found[key]["previous"] is None
    assert found["pipeline"]["detail"]["value"] >= found["pipeline"]["current"]["value"]
    # The ranking is the clients of the period, lowest margin first, and the capacity the next four weeks by team.
    [client] = [li for li in body["ranking"] if li["id"] == str(company_id)]
    assert client["revenue"]["value"] == fees
    assert all(len(row["cells"]) == home.CAPACITY_WEEKS for row in body["capacity"])
    team = [row for row in body["capacity"] if row["id"] == str(world.team_unit_id)]
    assert team
    assert team[0]["people"] >= 1


def test_cash_collected_compares_with_the_period_asked(world: World) -> None:
    client = owner(world)
    month = clock.now().strftime("%Y-%m")
    before = tiles(client.get(f"/api/v1/home?from={month}&to={month}").json())["cash_collected"]["current"]["value"]
    with tenant_context(world.organization_id):
        actor = actor_of(world, world.owner_membership_id)
        today = clock.now().date()
        payments.record(actor, {"company_id": world.company_id, "currency": "EGP", "amount_minor": 30_000,
                                "received_on": today, "reference": "home-1", "method": "transfer",
                                "allocations": []})  # fmt: skip
    found = tiles(client.get(f"/api/v1/home?from={month}&to={month}").json())
    assert found["cash_collected"]["current"] == {"value": before + 30_000, "reasons": []}
    assert found["cash_collected"]["previous"] == {"value": 0, "reasons": []}
    year = client.get(f"/api/v1/home?from={month}&to={month}&compare=year").json()
    assert year["compare_start"] == date(today.year - 1, today.month, 1).isoformat()
    none = client.get("/api/v1/home?compare=none").json()
    assert none["compare_start"] is None
    assert tiles(none)["cash_collected"]["previous"] is None


def test_N_17_money_without_a_rate_to_egp_is_unavailable_not_zero(world: World) -> None:
    with tenant_context(world.organization_id):
        actor = actor_of(world, world.owner_membership_id)
        payments.record(actor, {"company_id": world.company_id, "currency": "USD", "amount_minor": 10_000,
                                "received_on": clock.now().date(), "reference": "home-usd",
                                "method": "transfer", "allocations": []})  # fmt: skip
    found = tiles(owner(world).get("/api/v1/home").json())
    assert found["cash_collected"]["current"] == {"value": None, "reasons": ["missing_exchange_rate"]}


def test_figures_one_may_not_see_are_restricted(world: World) -> None:
    client, _ = person(world, "finance_staff")
    found = tiles(client.get("/api/v1/home?view=owner").json())
    assert found["pipeline"] == {"key": "pipeline", "unit": "money", "restricted": True, "current": None,
                                 "previous": None, "detail": None, "as_of_today": True}  # fmt: skip
    assert not found["revenue"]["restricted"]
    # A custom role with agency-wide cost but without the COST class sees revenue, never margin.
    with tenant_context(world.organization_id):
        actor = dataclasses.replace(actor_of(world, world.owner_membership_id), classes=frozenset())
        found_home = home.home(actor, "owner", this_month(), this_month(), "previous")
    margin = next(t for t in found_home.tiles if t.key == "margin")
    assert margin.current is None
    assert margin.previous is None
    assert all(li.margin_bp is None for li in found_home.ranking or [])


def test_what_needs_the_owners_attention(world: World) -> None:
    client = owner(world)
    view = register(client, world)
    [first] = client.get(f"/api/v1/invoices/{view['id']}/e-invoices").json()["submissions"]
    assert (
        send(client, "POST", f"/api/v1/e-invoices/{first['id']}/answer", {"errors": "Unknown buyer"}).status_code == 200
    )
    later = clock.now() + timedelta(days=120)  # every issued invoice is late by then
    with clock.use_clock(clock.FrozenClock(later)):
        body = client.get("/api/v1/home").json()
        lead_body = lead(world).get("/api/v1/home").json()
    attention = {a["key"]: a["count"] for a in body["attention"]}
    assert "approvals" not in attention  # nothing waits for the owner
    # The co-owner leads the team member's team: their leave request waits for them.
    assert {a["key"]: a["count"] for a in lead_body["attention"]}["approvals"] == 1
    assert attention["einvoices_rejected"] == 1
    assert attention["clients_overdue"] >= 1
    assert all(count > 0 for count in attention.values())  # only what needs someone
    assert tiles(body)["overdue"]["current"]["value"] > 0


# the finance home (S-09) -------------------------------------------------------------------------------------------


def test_finance_home_receivables_age_and_add_up(world: World) -> None:
    client, _ = person(world, "finance_manager")
    with clock.use_clock(clock.FrozenClock(clock.now() + timedelta(days=120))):
        body = client.get("/api/v1/home").json()
    assert body["view"] == "finance"
    found = tiles(body)
    assert list(found) == ["revenue", "cash_collected", "receivables", "overdue", "timesheets_last_week"]
    ageing = [f["value"] for f in body["ageing"]]
    assert len(ageing) == 5
    assert sum(ageing[1:]) > 0
    assert sum(ageing) == found["receivables"]["current"]["value"]
    assert sum(ageing[1:]) == found["overdue"]["current"]["value"]


def test_timesheet_compliance_counts_last_weeks_expected_people(world: World) -> None:
    client, _ = person(world, "finance_manager")
    with tenant_context(world.organization_id):
        last_week = week_start(clock.now().date()) - timedelta(days=7)
        Timesheet.objects.create(membership_id=world.member_membership_id, week_start=last_week, status="submitted",
                                 submitted_at=clock.now())  # fmt: skip
        week = [(last_week, last_week + timedelta(days=6))]
        capacity = people_schedule.weekly_capacity(directory.active_workers(), week)
        expected = {m for m, cells in capacity.items() if cells[0].minutes > 0}
    found = tiles(client.get("/api/v1/home").json())["timesheets_last_week"]
    assert world.member_membership_id in expected
    assert len(expected) > 1
    assert found["current"] == {"value": 10_000 // len(expected), "reasons": []}
    attention = {a["key"]: a["count"] for a in client.get("/api/v1/home").json()["attention"]}
    assert attention["timesheets_waiting"] >= 1


def test_no_capacity_last_week_is_unavailable(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    client, _ = person(world, "finance_manager")
    nobody = lambda people, weeks: {m: [WeekCapacity(0, 0, 0)] for m in people}  # noqa: E731 (all leave)
    monkeypatch.setattr(people_schedule, "weekly_capacity", nobody)
    found = tiles(client.get("/api/v1/home").json())["timesheets_last_week"]
    assert found["current"] == {"value": None, "reasons": [figures.NO_CAPACITY]}


# part 2: operations (S-04), project manager (S-07) and account manager (S-05) -----------------------------------------


def over_budget(world: World) -> None:
    """90 minutes logged against a project budget of 90: used up."""
    from contexts.delivery.models import BudgetLine

    with tenant_context(world.organization_id):
        BudgetLine.objects.filter(project_id=world.project_id).delete()
        BudgetLine.objects.create(project_id=world.project_id, job_role_id=world.job_role_id, minutes=90)
        refresh.refresh()


def late_work_in_review(world: World) -> None:
    with tenant_context(world.organization_id):
        yesterday = clock.now().date() - timedelta(days=1)
        Task.objects.filter(id=world.task_id).update(status="in_review", start_date=None, due_date=yesterday)


def test_operations_home_plans_people_and_watches_budgets(world: World) -> None:
    over_budget(world)
    late_work_in_review(world)
    client, _ = person(world, "operations_manager")
    body = client.get("/api/v1/home").json()
    assert body["view"] == "operations"
    found = tiles(body)
    assert list(found) == ["utilization", "capacity_booked", "timesheets_last_week"]
    # The team member is booked eight hours two weeks ahead: some of the next four weeks is confirmed.
    assert found["capacity_booked"]["as_of_today"]
    assert found["capacity_booked"]["current"]["value"] > 0
    attention = {a["key"]: a["count"] for a in body["attention"]}
    assert attention["projects_over"] == 1
    assert attention["tasks_overdue"] == 1
    [budget] = body["budgets"]
    assert (budget["kind"], budget["id"], budget["burn_bp"]) == ("project", str(world.project_id),
                                                                 {"value": 10_000, "reasons": []})  # fmt: skip
    assert body["capacity"]


def test_project_manager_home_covers_only_the_projects_they_manage(world: World) -> None:
    over_budget(world)
    late_work_in_review(world)
    client, pm = person(world, "project_manager")
    before = client.get("/api/v1/home").json()
    assert before["view"] == "project"
    assert tiles(before)["tasks_overdue"]["current"] == {"value": 0, "reasons": []}
    assert before["budgets"] == []
    with tenant_context(world.organization_id):
        Project.objects.filter(id=world.project_id).update(manager_id=pm)
    body = client.get("/api/v1/home").json()
    found = tiles(body)
    assert list(found) == ["revenue", "margin", "tasks_overdue", "in_review"]
    assert found["tasks_overdue"]["current"] == {"value": 1, "reasons": []}
    assert found["in_review"]["current"] == {"value": 1, "reasons": []}
    assert found["tasks_overdue"]["as_of_today"]
    assert [b["id"] for b in body["budgets"]] == [str(world.project_id)]
    assert {a["key"]: a["count"] for a in body["attention"]}["projects_over"] == 1


def test_account_manager_home_covers_only_their_clients(world: World) -> None:
    from contexts.commercial.models import Agreement, AgreementLine, AgreementVersion, BillingItem
    from contexts.crm.models import Company
    from contexts.resourcing.models import TimeEntry

    client, am = person(world, "account_manager")
    with tenant_context(world.organization_id):
        start = clock.now().date() - timedelta(days=3)
        Agreement.objects.filter(id=world.agreement_id).update(kind="retainer")
        BillingItem.objects.update(amount_minor=0)
        AgreementVersion.objects.filter(agreement_id=world.agreement_id).update(
            start_date=start, end_date=None, retainer_fee_minor=500_000, overage_rate_minor=None,
        )  # fmt: skip
        AgreementLine.objects.filter(version__agreement_id=world.agreement_id).update(allowance=True, quantity=1)
        TimeEntry.objects.filter(timesheet_id=world.timesheet_id).update(billable=True)
        approve_time(world)
        refresh.refresh()  # 90 minutes against an allowance of one hour
    before = client.get("/api/v1/home").json()
    assert before["view"] == "account"
    assert (before["ranking"], before["budgets"]) == ([], [])  # not their client yet
    with tenant_context(world.organization_id):
        company_id = Project.objects.get(id=world.project_id).company_id
        assert company_id is not None
        Company.objects.filter(id=company_id).update(account_manager_id=am)
    body = client.get("/api/v1/home").json()
    assert list(tiles(body)) == ["revenue", "margin", "cash_collected", "overdue"]
    [retainer] = body["budgets"]
    assert (retainer["kind"], retainer["used_minutes"], retainer["budget_minutes"]) == ("retainer", 90, 60)
    assert [li["id"] for li in body["ranking"]] == [str(company_id)]
    assert {a["key"]: a["count"] for a in body["attention"]}["retainers_over"] == 1


# part 3: sales (S-06), HR (S-10) and My work (S-08) -------------------------------------------------------------------


def test_sales_home_wins_rate_target_and_pipeline_by_stage(world: World) -> None:
    from contexts.crm.models import Activity, Opportunity

    with tenant_context(world.organization_id):
        Opportunity.objects.filter(id=world.opportunity_id).update(
            expected_close=clock.now().date() - timedelta(days=1)
        )
        Activity.objects.filter(id=world.activity_id).update(owner_id=world.owner_membership_id, done_at=None,
                                                             due_at=clock.now() - timedelta(hours=1))  # fmt: skip
        open_deals = Opportunity.objects.filter(stage__outcome="open").count()
    body = owner(world).get("/api/v1/home?view=sales").json()
    assert body["view"] == "sales"
    found = tiles(body)
    assert list(found) == ["won", "win_rate", "target", "pipeline"]
    # The second opportunity was won this month (it became the agreement); none was lost.
    assert found["won"]["current"]["value"] > 0
    assert found["win_rate"]["current"] == {"value": 10_000, "reasons": []}
    assert found["win_rate"]["previous"] == {"value": None, "reasons": ["no_closed_deals"]}
    assert found["target"]["current"] == {"value": None, "reasons": ["no_target"]}  # never 0%
    assert sum(st["count"] for st in body["stages"]) == open_deals
    attention = {a["key"]: a["count"] for a in body["attention"]}
    assert attention["deals_past_close"] == 1
    assert attention["activities_overdue"] == 1


def test_a_sales_rep_sees_only_their_own_deals(world: World) -> None:
    rep, _ = person(world, "sales_rep")
    body = rep.get("/api/v1/home").json()
    assert body["view"] == "sales"
    assert body["stages"] == []
    assert tiles(body)["win_rate"]["current"] == {"value": None, "reasons": ["no_closed_deals"]}


def test_hr_home_counts_people_and_who_is_away(world: World) -> None:
    from contexts.people.models import LeaveRequest

    client = owner(world)
    before = tiles(client.get("/api/v1/home?view=people").json())
    assert list(before) == ["headcount", "on_leave_today", "leave_pending"]
    assert before["headcount"]["current"]["value"] >= 2
    assert before["leave_pending"]["current"]["value"] >= 1  # the team member's request
    with tenant_context(world.organization_id):
        today = clock.now().date()
        LeaveRequest.objects.filter(id=world.leave_request_id).update(status="approved", start_date=today,
                                                                      end_date=today + timedelta(days=1))  # fmt: skip
    body = client.get("/api/v1/home?view=people").json()
    assert tiles(body)["on_leave_today"]["current"] == {"value": 1, "reasons": []}
    [away] = body["away"]
    assert (away["membership_id"], away["start_date"]) == (str(world.member_membership_id), today.isoformat())
    assert "reason" not in away  # never why


def test_my_work_lists_ones_tasks_by_urgency(world: World) -> None:
    with tenant_context(world.organization_id):
        yesterday = clock.now().date() - timedelta(days=1)
        Task.objects.filter(id=world.task_id).update(start_date=None, due_date=yesterday)
    body = member(world).get("/api/v1/home").json()
    assert (body["view"], body["views"]) == ("member", ["member"])
    found = tiles(body)
    assert list(found) == ["my_overdue", "my_week", "my_booked"]
    assert found["my_overdue"]["current"] == {"value": 1, "reasons": []}
    first = body["tasks"][0]
    assert (first["id"], first["when"]) == (str(world.task_id), "overdue")
    assert all(t["status"] not in ("done", "cancelled") for t in body["tasks"])
    assert body["leave"]
    assert all(set(li) >= {"name", "available", "granted"} for li in body["leave"])
