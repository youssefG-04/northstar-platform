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
from contexts.delivery.models import Project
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
from tests.test_delivery import lead, owner, person, send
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
        assert home.views(actor_of(world, world.owner_membership_id)) == ["owner", "finance"]
    assert views_of(world, "finance_manager") == ["finance", "owner"]
    assert views_of(world, "finance_staff") == ["finance", "owner"]
    # Homes not built yet (S1.10b parts 2 and 3) are not offered; someone with none gets the empty state.
    assert views_of(world, "sales_rep") == []
    assert views_of(world, "team_member") == []


def test_a_home_one_may_not_open_falls_back_to_ones_own(world: World) -> None:
    client, _ = person(world, "finance_manager")
    assert client.get("/api/v1/home?view=owner").json()["view"] == "owner"  # allowed: agency-wide cost
    assert client.get("/api/v1/home").json()["view"] == "finance"
    rep, _ = person(world, "sales_rep")
    body = rep.get("/api/v1/home?view=owner").json()
    assert (body["view"], body["views"], body["tiles"]) == (None, [], [])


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
