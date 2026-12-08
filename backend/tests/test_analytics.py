"""S1.10: analytics read models, profitability, burn and utilization (FR-ANA-01..03). Rules L-15 (no invented
revenue allocation or profit), L-16 (client media spend is never agency revenue), N-17 (missing inputs show
unavailable, never zero), and the 80% / 100% burn alerts (FR-ANA-02).

The world (tests/support.py): an approved agreement funding one billable project, where the team member has 90
minutes in an open week today; an issued invoice of 100.00 before tax on that agreement (a line of no project), with
part of it credited; a campaign on the project; and a pending leave request of the team member."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from django.db.models import Sum

from contexts.analytics.application import refresh, reports
from contexts.analytics.domain import figures
from contexts.analytics.domain.figures import Figure
from contexts.analytics.models import Burn, ProjectMonth, Refresh
from contexts.billing.models import CreditLine, InvoiceLine
from contexts.delivery.models import BudgetLine, Campaign, Project
from contexts.iam.models import Membership
from contexts.iam.policy import load_actor
from contexts.people.models import LeaveRequest
from contexts.resourcing.application.bookings import week_start
from contexts.resourcing.models import TimeEntry, Timesheet
from kernel import clock, outbox, schedule
from kernel.tenancy import tenant_context
from tests.support import World, build_world
from tests.test_delivery import owner, person

pytestmark = pytest.mark.django_db

COST_PER_HOUR = 60_000  # EGP 600.00


@pytest.fixture
def world() -> World:
    return build_world("Analytics")


def this_month() -> str:
    return clock.now().strftime("%Y-%m")


def actor_of(world: World, membership_id: uuid.UUID) -> Any:
    return load_actor(Membership.objects.get(id=membership_id), mfa_enabled=True)


def approve_time(world: World, cost: int | None = COST_PER_HOUR) -> None:
    Timesheet.objects.filter(id=world.timesheet_id).update(status="approved")
    TimeEntry.objects.filter(timesheet_id=world.timesheet_id).update(cost_minor_per_hour=cost)


def billed_fees() -> int:
    """What the issued invoice billed before tax, less the credit note: the project's revenue."""
    lines = InvoiceLine.objects.filter(invoice__status="issued").aggregate(s=Sum("net_minor"))["s"] or 0
    credited = CreditLine.objects.aggregate(s=Sum("net_minor"))["s"] or 0
    return int(lines - credited)


def project_line(world: World, membership_id: uuid.UUID | None = None) -> reports.ProfitLine:
    found = reports.profitability(actor_of(world, membership_id or world.owner_membership_id), "project",
                                  this_month(), this_month())  # fmt: skip
    [line] = [li for li in found.lines if li.id == world.project_id]
    return line


# pure rules -------------------------------------------------------------------------------------------------------


def test_figures_are_known_or_unavailable_with_every_reason() -> None:
    known, missing = Figure.known(100), Figure.unavailable(figures.MISSING_COST_RATES)
    assert figures.total([known, Figure.known(50)]) == Figure.known(150)
    assert figures.total([known, missing, Figure.unavailable(figures.MISSING_EXCHANGE_RATE)]).reasons == (
        figures.MISSING_COST_RATES, figures.MISSING_EXCHANGE_RATE,
    )  # fmt: skip
    assert figures.margin(Figure.known(1_000), Figure.known(600)) == Figure.known(400)
    assert figures.margin_bp(Figure.known(1_000), Figure.known(600)) == Figure.known(4_000)
    assert figures.margin_bp(Figure.known(0), Figure.known(600)).reasons == (figures.NO_REVENUE,)
    assert figures.utilization_bp(30, 0).reasons == (figures.NO_CAPACITY,)
    assert figures.cost(500, 0, Figure.known(100)) == Figure.known(600)
    assert figures.cost(500, 30, Figure.known(100)).reasons == (figures.MISSING_COST_RATES,)


def test_burn_thresholds_are_reached_once_each() -> None:
    assert figures.crossed(0, 7_999) == []
    assert figures.crossed(0, 8_000) == [8_000]
    assert figures.crossed(0, 12_000) == [8_000, 10_000]
    assert figures.crossed(8_000, 9_500) == []
    assert figures.crossed(8_000, 10_000) == [10_000]


# profitability ----------------------------------------------------------------------------------------------------


def test_profit_is_revenue_less_approved_time_at_standard_cost_and_direct_costs(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        refresh.refresh()
        line = project_line(world)
        fees = billed_fees()
    assert fees > 0
    assert line.revenue == Figure.known(fees)  # the agreement funds this project only: its fees are the project's
    assert line.cost == Figure.known(90_000)  # 1.5 hours at 600.00
    assert line.margin == Figure.known(fees - 90_000)
    assert line.approved_minutes == line.logged_minutes == 90


def test_L_15_fees_of_an_agreement_funding_two_projects_are_not_shared_out(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        second = Project.objects.get(id=world.project_id)
        second.pk, second.id, second.number, second.name = None, uuid.uuid4(), "SECOND-1", "Second project"
        second.save(force_insert=True)
        refresh.refresh()
        line = project_line(world)
        owner = actor_of(world, world.owner_membership_id)
        client = reports.profitability(owner, "client", this_month(), this_month())
        by_project = reports.profitability(owner, "project", this_month(), this_month())
        by_agreement = reports.profitability(owner, "agreement", this_month(), this_month())
        fees = billed_fees()
        company_id = Project.objects.get(id=world.project_id).company_id
        agreement_id = Project.objects.get(id=world.project_id).agreement_id
    assert line.revenue == Figure.unavailable(figures.SHARED_AGREEMENT)
    assert line.margin == Figure.unavailable(figures.SHARED_AGREEMENT)
    assert line.cost == Figure.known(90_000)  # what is known stays known
    [company] = [li for li in client.lines if li.id == company_id]
    assert company.revenue == Figure.known(fees)  # the client's revenue is known: it is the client's agreement
    assert company.margin == Figure.known(fees - 90_000)
    # By project, the agreement's fees are a line of their own, last, with no margin; the total is the same both ways.
    across = by_project.lines[-1]
    assert across.id is None
    assert across.revenue == Figure.known(fees)
    assert across.cost == across.margin == Figure.unavailable(figures.SHARED_AGREEMENT)
    assert by_project.total.revenue == client.total.revenue == Figure.known(fees)
    assert by_project.total.margin == client.total.margin == Figure.known(fees - 90_000)
    # By agreement, both projects' work and the agreement's fees are one line, with a margin.
    [agreement] = [li for li in by_agreement.lines if li.id == agreement_id]
    assert agreement.margin == Figure.known(fees - 90_000)
    assert by_agreement.total == client.total


def test_work_for_no_client_is_internal_and_counts_in_the_total(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        Project.objects.filter(id=world.project_id).update(company_id=None)
        refresh.refresh()
        owner = actor_of(world, world.owner_membership_id)
        client = reports.profitability(owner, "client", this_month(), this_month())
        by_project = reports.profitability(owner, "project", this_month(), this_month())
    [internal] = [li for li in client.lines if li.id is None]
    assert internal.cost == Figure.known(90_000)
    assert client.total.cost == by_project.total.cost == Figure.known(90_000)
    assert client.total.approved_minutes == by_project.total.approved_minutes == 90


def test_L_15_N_17_time_without_a_standard_cost_makes_cost_and_margin_unavailable(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world, cost=None)
        refresh.refresh()
        line = project_line(world)
    assert line.cost == Figure.unavailable(figures.MISSING_COST_RATES)
    assert line.margin == Figure.unavailable(figures.MISSING_COST_RATES)
    assert line.margin_bp == Figure.unavailable(figures.MISSING_COST_RATES)
    assert line.revenue.available


def test_N_17_the_api_says_unavailable_and_why_never_zero(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world, cost=None)
    response = owner(world).get("/api/v1/analytics/profitability", {"by": "project"})
    assert response.status_code == 200, response.content
    body = response.json()
    [line] = [li for li in body["lines"] if li["id"] == str(world.project_id)]
    assert line["cost"] == {"value": None, "reasons": ["missing_cost_rates"]}
    assert line["margin"] == {"value": None, "reasons": ["missing_cost_rates"]}
    assert body["total"]["cost"]["value"] is None
    assert body["currency"] == "EGP"
    assert body["cost_visible"] is True


def test_L_16_client_media_spend_is_never_agency_revenue(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        Campaign.objects.filter(id=world.campaign_id).update(media_budget_minor=1_000_000, currency="EGP",
                                                             start_date=clock.now().date())  # fmt: skip
        refresh.refresh()
        line = project_line(world)
        fees = billed_fees()
    assert line.media == Figure.known(1_000_000)  # 10,000.00, shown on its own
    assert line.revenue == Figure.known(fees)
    assert line.margin == Figure.known(fees - 90_000)


def test_money_in_another_currency_without_a_rate_is_unavailable_not_guessed(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        Campaign.objects.filter(id=world.campaign_id).update(media_budget_minor=500_00, currency="USD",
                                                             start_date=clock.now().date())  # fmt: skip
        refresh.refresh()
        line = project_line(world)
    assert line.media == Figure.unavailable(figures.MISSING_EXCHANGE_RATE)
    assert line.revenue.available  # the fees are in EGP


def test_cost_and_margin_need_the_cost_class(world: World) -> None:
    _, head = person(world, "department_head")  # finance.cost R:D, without COST
    with tenant_context(world.organization_id):
        approve_time(world)
        found = reports.profitability(actor_of(world, head), "project", this_month(), this_month())
    assert found.cost_visible is False
    assert found.total.cost is None
    assert found.total.margin is None


def test_a_project_manager_sees_the_profitability_of_their_own_projects_only(world: World) -> None:
    _, pm = person(world, "project_manager")
    with tenant_context(world.organization_id):
        approve_time(world)
        refresh.refresh()
        before = reports.profitability(actor_of(world, pm), "project", this_month(), this_month())
        Project.objects.filter(id=world.project_id).update(manager_id=pm)
        after = reports.profitability(actor_of(world, pm), "project", this_month(), this_month())
    assert before.lines == []
    assert [li.id for li in after.lines] == [world.project_id]


def test_month_ranges_are_checked(world: World) -> None:
    client = owner(world)
    assert client.get("/api/v1/analytics/profitability", {"from": "2027-05", "to": "2027-01"}).status_code == 422
    assert client.get("/api/v1/analytics/profitability", {"from": "2024-01", "to": "2027-01"}).status_code == 422
    assert client.get("/api/v1/analytics/profitability", {"from": "2027-13"}).status_code == 422


# burn (FR-ANA-02) -------------------------------------------------------------------------------------------------


@pytest.fixture
def alerts(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """The burn alerts emitted (the application role may write the outbox, not read it)."""
    sent: list[dict[str, Any]] = []

    def emit(kind: str, payload: dict[str, Any]) -> uuid.UUID:
        if kind == "analytics.burn_threshold":
            sent.append(payload)
        return uuid.uuid4()

    monkeypatch.setattr(outbox, "emit", emit)
    return sent


def test_FR_ANA_02_a_project_budget_alerts_its_manager_at_80_and_100_percent_once_each(
    world: World, alerts: list[dict[str, Any]]
) -> None:
    with tenant_context(world.organization_id):
        BudgetLine.objects.filter(project_id=world.project_id).delete()
        BudgetLine.objects.create(project_id=world.project_id, job_role_id=world.job_role_id, minutes=100)
        refresh.refresh()  # 90 of 100 minutes logged
        first = list(alerts)
        refresh.refresh()
        again = list(alerts)
        BudgetLine.objects.filter(project_id=world.project_id).update(minutes=90)
        refresh.refresh()
        last = list(alerts)
        [burn] = reports.burns(actor_of(world, world.owner_membership_id), "project")
    assert [(a["threshold"], a["recipients"]) for a in first] == [(80, [str(world.owner_membership_id)])]
    assert again == first  # announced once
    assert [a["threshold"] for a in last] == [80, 100]
    assert (burn.used_minutes, burn.budget_minutes, burn.burn_bp) == (90, 90, Figure.known(10_000))


def test_a_retainer_alerts_its_account_manager_when_the_allowance_is_used(
    world: World, alerts: list[dict[str, Any]]
) -> None:
    from contexts.commercial.models import Agreement, AgreementLine, AgreementVersion, BillingItem
    from contexts.crm.models import Company

    _, am = person(world, "account_manager")
    with tenant_context(world.organization_id):
        start = clock.now().date() - timedelta(days=3)
        Agreement.objects.filter(id=world.agreement_id).update(kind="retainer")
        BillingItem.objects.update(amount_minor=0)
        AgreementVersion.objects.filter(agreement_id=world.agreement_id).update(
            start_date=start, end_date=None, retainer_fee_minor=500_000, overage_rate_minor=None,
        )  # fmt: skip
        AgreementLine.objects.filter(version__agreement_id=world.agreement_id).update(allowance=True, quantity=1)
        client = Project.objects.get(id=world.project_id).company_id
        assert client is not None
        Company.objects.filter(id=client).update(account_manager_id=am)
        TimeEntry.objects.filter(timesheet_id=world.timesheet_id).update(billable=True)
        refresh.refresh()  # 90 minutes against an allowance of one hour
        sent = list(alerts)
        [burn] = Burn.objects.filter(kind="retainer")
    assert (burn.budget_minutes, burn.used_minutes) == (60, 90)
    assert [(a["kind"], a["threshold"], a["recipients"]) for a in sent] == [("retainer", 100, [str(am)])]


# utilization (FR-ANA-03) --------------------------------------------------------------------------------------------


def test_FR_ANA_03_leave_comes_out_of_capacity_not_out_of_utilization(world: World) -> None:
    with tenant_context(world.organization_id):
        leave = LeaveRequest.objects.get(id=world.leave_request_id)
        refresh.refresh()
        actor = actor_of(world, world.owner_membership_id)
        before = reports.utilization(actor, "person", leave.start_date, leave.end_date)
        LeaveRequest.objects.filter(id=leave.id).update(status="approved")
        refresh.refresh()
        after = reports.utilization(actor, "person", leave.start_date, leave.end_date)
    [was] = [li for li in before.lines if li.id == world.member_membership_id]
    [now] = [li for li in after.lines if li.id == world.member_membership_id]
    assert now.leave_minutes > 0
    assert was.leave_minutes == 0
    assert now.capacity_minutes == was.capacity_minutes - now.leave_minutes


def test_utilization_is_billable_time_over_capacity(world: World) -> None:
    with tenant_context(world.organization_id):
        TimeEntry.objects.filter(timesheet_id=world.timesheet_id).update(billable=True)
        refresh.refresh()
        today = clock.now().date()
        found = reports.utilization(actor_of(world, world.owner_membership_id), "person", today - timedelta(days=6),
                                    today)  # fmt: skip
        this_week = week_start(today)
    [member] = [li for li in found.lines if li.id == world.member_membership_id]
    assert member.billable_minutes == 90
    assert member.utilization_bp == figures.utilization_bp(90, member.capacity_minutes)
    assert found.weeks == [this_week]  # one week starts in the range; the answer says which


def test_people_see_their_own_utilization_only(world: World) -> None:
    with tenant_context(world.organization_id):
        refresh.refresh()
        today = clock.now().date()
        found = reports.utilization(actor_of(world, world.member_membership_id), "person", today.replace(day=1),
                                    today)  # fmt: skip
    assert {li.id for li in found.lines} <= {world.member_membership_id}


# keeping the read models current ----------------------------------------------------------------------------------


def test_the_read_models_are_built_on_first_read_and_rebuilt_from_sources_alone(world: World) -> None:
    with tenant_context(world.organization_id):
        assert not Refresh.objects.exists()
        approve_time(world)
        project_line(world)  # first read builds
        first = sorted((r.project_id, r.month, r.cost_minor, r.fee_minor) for r in ProjectMonth.objects.all())
        refresh.refresh()
        again = sorted((r.project_id, r.month, r.cost_minor, r.fee_minor) for r in ProjectMonth.objects.all())
    assert first == again != []


def test_the_nightly_reconciliation_records_drift_and_repairs_it(world: World) -> None:
    with tenant_context(world.organization_id):
        approve_time(world)
        refresh.refresh()
        assert refresh.reconcile() == {}
        ProjectMonth.objects.filter(project_id=world.project_id).update(cost_minor=1)  # a missed event
        drift = refresh.reconcile()
        row = Refresh.objects.get()
        repaired = ProjectMonth.objects.get(project_id=world.project_id).cost_minor
    assert drift == {"cost_minor": {"stored": 1, "source": 90_000}}
    assert row.drift == drift
    assert row.reconciled_at is not None
    assert repaired == 90_000


def test_source_events_ask_for_a_rebuild(world: World) -> None:
    from contexts.analytics import handlers
    from kernel.events import Event

    with tenant_context(world.organization_id):
        approve_time(world)
        handlers._changed(Event(uuid.uuid4(), world.organization_id, "approvals.decided", {}, ""))
        assert ProjectMonth.objects.get(project_id=world.project_id).cost_minor == 90_000


def test_daily_jobs_run_per_organization_in_its_own_context(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    registered = set(schedule.jobs())
    other = build_world("Analytics other")
    seen: list[tuple[uuid.UUID | None, date]] = []

    def job(day: date) -> None:
        from kernel.tenancy import current_organization_id

        seen.append((current_organization_id(), day))

    monkeypatch.setattr(schedule, "organizations", lambda: [str(world.organization_id), str(other.organization_id)])
    monkeypatch.setattr(schedule, "_JOBS", {"test.job": job})
    assert schedule.run_daily("2027-02-01") == 2
    assert seen == [(world.organization_id, date(2027, 2, 1)), (other.organization_id, date(2027, 2, 1))]
    assert {"analytics.reconcile", "approvals.remind_overdue"} <= registered
