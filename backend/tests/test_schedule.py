"""S1.6b: bookings and the resource schedule. Rules N-11 (tentative work is never part of confirmed totals) and N-12
(leave lowers capacity; planning over it needs a reason), who may book whom, splitting, moving, confirming a won deal,
and what leave, lost deals and closed projects do to the schedule.

The world (tests/support.py): the Owner manages "Launch", a billable project with the team member on it."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from django.core import mail
from django.test import Client

from contexts.crm.models import Opportunity
from contexts.iam.models import Membership
from contexts.people.application import profiles, schedule
from contexts.resourcing.application import bookings
from contexts.resourcing.domain.bookings import BookingError, Plan, check_leave, check_plan, utilization
from contexts.resourcing.models import Booking
from kernel import clock, outbox
from kernel.events import dispatch_event
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world, next_working_days
from tests.test_delivery import lead, member, owner, person, send

pytestmark = pytest.mark.django_db
HOUR = 60


@pytest.fixture
def world() -> World:
    """Without the booking every world starts with, so totals are the test's own."""
    made = build_world("Schedule")
    with tenant_context(made.organization_id):
        Booking.objects.all().delete()
    return made


def coming(weeks: int = 2) -> date:
    return clock.now().date() + timedelta(days=7 * weeks)


def book(client: Client, world: World, **extra: Any) -> Any:
    body: dict[str, Any] = {"membership_id": str(world.member_membership_id), "project_id": str(world.project_id),
                            "week_start": coming().isoformat(), "minutes": 16 * HOUR, **extra}  # fmt: skip
    return send(client, "POST", "/api/v1/bookings", {k: v for k, v in body.items() if v is not None})


def codes(response: Any) -> list[tuple[str, str]]:
    assert response.status_code == 422, response.content
    return [(e["field"], e["code"]) for e in response.json()["errors"]]


def team(client: Client, weeks: int = 8) -> Any:
    response = client.get("/api/v1/capacity", {"weeks": weeks})
    assert response.status_code == 200, response.content
    return response.json()


def cell(client: Client, world: World, week: str) -> Any:
    row = next(p for p in team(client)["people"] if p["membership_id"] == str(world.member_membership_id))
    return next(c for c in row["cells"] if c["week_start"] == week)


def approve_leave(world: World, start: date, end: date, units: str) -> None:
    asked = send(member(world), "POST", "/api/v1/leave/requests",
                 {"leave_type_id": str(world.leave_type_id), "start_date": start.isoformat(),
                  "end_date": end.isoformat(), "units": units})  # fmt: skip
    assert asked.status_code == 201, asked.content
    path = f"/api/v1/approvals/{asked.json()['approval_id']}/decide"
    decided = send(lead(world), "POST", path, {"decision": "approve"})
    assert decided.status_code == 200, decided.content


# pure rules --------------------------------------------------------------------------------------------------------


def test_N_11_a_booking_names_one_person_or_role_and_one_project_or_deal() -> None:
    who, what = uuid.uuid4(), uuid.uuid4()
    check_plan(Plan(who, None, what, None, "confirmed", 60))
    check_plan(Plan(None, who, None, what, "tentative", 60))
    for plan, code in (
        (Plan(who, who, what, None, "confirmed", 60), "person_or_role"),
        (Plan(None, None, what, None, "confirmed", 60), "person_or_role"),
        (Plan(who, None, what, what, "tentative", 60), "project_or_deal"),
        (Plan(who, None, None, what, "confirmed", 60), "deal_is_tentative"),
        (Plan(who, None, what, None, "confirmed", 0), "invalid_minutes"),
    ):
        with pytest.raises(BookingError, match=code):
            check_plan(plan)
    check_leave(2400, 2400, 480, "")  # exactly what is left after leave
    with pytest.raises(BookingError, match="on_leave"):
        check_leave(2401, 2400, 480, "")
    check_leave(2401, 2400, 480, "Launch week, agreed with Nour")
    check_leave(9999, 2400, 0, "")  # over capacity without leave is allowed, and shown
    assert (utilization(1200, 2400), utilization(60, 0)) == (50, None)


# N-11 --------------------------------------------------------------------------------------------------------------


def test_N_11_tentative_work_is_never_part_of_confirmed_totals(world: World) -> None:
    boss = owner(world)
    created = book(boss, world)
    assert created.status_code == 201, created.content
    week = created.json()[0]["week_start"]
    deal = book(boss, world, project_id=None, opportunity_id=str(world.opportunity_id), confidence="tentative",
                minutes=40 * HOUR)  # fmt: skip
    assert deal.status_code == 201, deal.content
    c = cell(boss, world, week)
    assert (c["confirmed_minutes"], c["tentative_minutes"]) == (16 * HOUR, 40 * HOUR)
    assert (c["capacity_minutes"], c["utilization"], c["over"]) == (40 * HOUR, 40, False)
    total = next(t for t in team(boss)["totals"] if t["week_start"] == week)
    assert (total["confirmed_minutes"], total["tentative_minutes"]) == (16 * HOUR, 40 * HOUR)
    refused = book(boss, world, project_id=None, opportunity_id=str(world.opportunity_id))
    assert codes(refused) == [("confidence", "deal_is_tentative")]
    assert refused.json()["rule"] == "N-11"


def test_unfilled_roles_are_demand_without_capacity(world: World) -> None:
    boss = owner(world)
    role = str(world.job_role_id)
    assert book(boss, world, membership_id=None, job_role_id=role, weeks=3).status_code == 201
    view = team(boss)
    assert [r["job_role"]["id"] for r in view["roles"]] == [role]
    assert sum(c["confirmed_minutes"] for c in view["roles"][0]["cells"]) == 48 * HOUR
    assert sum(t["confirmed_minutes"] for t in view["totals"]) == 0


# N-12 --------------------------------------------------------------------------------------------------------------


def test_N_12_planning_over_leave_needs_a_reason_and_tells_the_project_manager(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    boss = owner(world)
    start, end = next_working_days(2, after_days=28)
    booked = book(boss, world, week_start=start.isoformat(), minutes=36 * HOUR)
    week = booked.json()[0]["week_start"]
    approve_leave(world, start, end, "2")
    c = cell(boss, world, week)
    assert c["leave_minutes"] > 0
    assert c["capacity_minutes"] == 40 * HOUR - c["leave_minutes"]
    refused = book(boss, world, week_start=start.isoformat(), minutes=8 * HOUR)
    assert codes(refused) == [("override_reason", "on_leave")]
    assert refused.json()["rule"] == "N-12"
    reason = "Launch day, agreed with them"
    allowed = book(boss, world, week_start=start.isoformat(), minutes=8 * HOUR, override_reason=reason)
    assert allowed.status_code == 201, allowed.content
    with tenant_context(world.organization_id):
        assert AuditEvent.objects.filter(changes__override_reason=reason).exists()
        sent: list[tuple[str, dict[str, Any]]] = []
        monkeypatch.setattr(outbox, "emit", lambda kind, payload: sent.append((kind, payload)))
        bookings.report_conflicts(world.member_membership_id, start, end)
    ((kind, payload),) = sent
    assert kind == "resourcing.overbooked"
    assert (payload["managers"], payload["week"]) == ([str(world.owner_membership_id)], week)
    assert set(payload) == {"managers", "name", "week"}  # N-12: the alert names the week, not the leave


def test_weekly_capacity_of_many_people_matches_each_persons_own(world: World) -> None:
    start, end = next_working_days(2, after_days=28)
    approve_leave(world, start, end, "2")
    with tenant_context(world.organization_id):
        weeks = bookings.shown_weeks(clock.now().date(), 12)
        people = [world.member_membership_id, world.owner_membership_id]
        figures = schedule.weekly_capacity(people, weeks)
        for m in people:
            for (first, last), got in zip(weeks, figures[m], strict=True):
                own = profiles.capacity_of(m, first, last)
                assert (got.minutes, got.leave_minutes) == (own["minutes"], own["leave_minutes"])


# who may book whom -------------------------------------------------------------------------------------------------


def test_a_project_manager_books_the_team_of_their_own_project(world: World) -> None:
    pm, pm_id = person(world, "project_manager")
    made = send(owner(world), "POST", "/api/v1/projects",
                {"name": "Brand refresh", "start_date": clock.now().date().isoformat(),
                 "manager_id": str(pm_id)}).json()  # fmt: skip
    mine = {"project_id": made["id"]}
    assert codes(book(pm, world, **mine)) == [("membership_id", "not_bookable")]  # not on the team yet
    added = send(pm, "POST", f"/api/v1/projects/{made['id']}/members",
                 {"membership_id": str(world.member_membership_id)})  # fmt: skip
    assert added.status_code < 300, added.content
    ok = book(pm, world, **mine)
    assert ok.status_code == 201, ok.content
    assert codes(book(pm, world)) == [("project_id", "not_bookable")]  # someone else's project
    # another project's booking counts towards the person's load, but is not the PM's to see or change
    other = book(owner(world), world, minutes=8 * HOUR).json()[0]
    assert cell(pm, world, other["week_start"])["confirmed_minutes"] == 24 * HOUR
    assert [b["id"] for b in pm.get("/api/v1/bookings").json()] == [ok.json()[0]["id"]]
    assert send(pm, "DELETE", f"/api/v1/bookings/{other['id']}", version=1).status_code == 404


def test_people_see_their_own_weeks_and_never_a_deals_name(world: World) -> None:
    book(owner(world), world, project_id=None, opportunity_id=str(world.opportunity_id), confidence="tentative")
    me = member(world)
    view = team(me)
    assert [p["membership_id"] for p in view["people"]] == [str(world.member_membership_id)]
    assert view["can_manage"] is False
    (mine,) = me.get("/api/v1/bookings").json()
    assert (mine["work_name"], mine["confidence"], mine["can_edit"]) == ("", "tentative", False)
    assert book(me, world).status_code == 403


# changing the plan -------------------------------------------------------------------------------------------------


def test_bookings_move_split_and_keep_the_past(world: World) -> None:
    boss = owner(world)
    b = book(boss, world).json()[0]
    path = f"/api/v1/bookings/{b['id']}"
    assert send(boss, "PATCH", path, {"minutes": 60}).status_code == 428
    assert send(boss, "PATCH", path, {"minutes": 60}, 9).status_code == 412
    later = (date.fromisoformat(b["week_start"]) + timedelta(days=10)).isoformat()
    moved = send(boss, "PATCH", path, {"week_start": later, "note": "After the shoot"}, b["version"]).json()
    assert moved["week_start"] == (date.fromisoformat(b["week_start"]) + timedelta(days=7)).isoformat()
    halves = send(boss, "POST", f"{path}/split",
                  {"minutes": 6 * HOUR, "membership_id": str(world.owner_membership_id)}, moved["version"])  # fmt: skip
    assert halves.status_code == 200, halves.content
    assert [(x["minutes"], x["membership_id"]) for x in halves.json()] == [
        (10 * HOUR, str(world.member_membership_id)), (6 * HOUR, str(world.owner_membership_id)),
    ]  # fmt: skip
    version = halves.json()[0]["version"]
    assert codes(send(boss, "POST", f"{path}/split", {"minutes": 10 * HOUR}, version)) == [("minutes", "invalid_split")]
    past = (clock.now().date() - timedelta(days=21)).isoformat()
    assert codes(send(boss, "PATCH", path, {"week_start": past}, version)) == [("week_start", "past_week")]
    with tenant_context(world.organization_id):
        Booking.objects.filter(id=b["id"]).update(week_start=past)
    assert send(boss, "DELETE", path, version=version).status_code == 409


def test_N_11_a_won_deals_bookings_become_confirmed_work_on_its_project(world: World) -> None:
    boss = owner(world)
    deal = str(world.opportunity_id)
    book(boss, world, project_id=None, opportunity_id=deal, confidence="tentative", weeks=2)
    body = {"opportunity_id": deal, "project_id": str(world.project_id)}
    assert codes(send(boss, "POST", "/api/v1/bookings/confirm", body)) == [("opportunity_id", "deal_not_won")]

    # the deal that became the world's agreement (and project)
    with tenant_context(world.organization_id):
        won = str(Opportunity.objects.get(stage__outcome="won", company_id=world.client_id).id)
    planned = book(boss, world, project_id=None, opportunity_id=won, confidence="tentative", weeks=2)
    assert planned.status_code == 201, planned.content
    confirmed = send(boss, "POST", "/api/v1/bookings/confirm", {**body, "opportunity_id": won})
    assert confirmed.status_code == 200, confirmed.content
    assert [(b["confidence"], b["project_id"], b["opportunity_id"]) for b in confirmed.json()] == [
        ("confirmed", str(world.project_id), None)
    ] * 2
    other = send(boss, "POST", "/api/v1/projects",
                 {"name": "Internal", "start_date": clock.now().date().isoformat()}).json()  # fmt: skip
    book(boss, world, project_id=None, opportunity_id=won, confidence="tentative")
    wrong = send(boss, "POST", "/api/v1/bookings/confirm", {"opportunity_id": won, "project_id": other["id"]})
    assert codes(wrong) == [("project_id", "other_client")]


def test_lost_deals_and_closed_projects_free_the_weeks_ahead(world: World) -> None:
    boss = owner(world)
    this_week = book(boss, world, week_start=clock.now().date().isoformat()).json()[0]
    book(boss, world, weeks=2)
    with tenant_context(world.organization_id):
        assert bookings.release(project_id=world.project_id) == 2
        assert [str(b.id) for b in Booking.objects.all()] == [this_week["id"]]
        assert AuditEvent.objects.filter(action="resourcing.booking.released").count() == 2


def test_events_from_other_contexts_reach_the_schedule(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    boss = owner(world)
    start, end = next_working_days(2, after_days=28)
    book(boss, world, week_start=start.isoformat(), minutes=36 * HOUR)
    book(boss, world, project_id=None, opportunity_id=str(world.opportunity_id), confidence="tentative")
    approve_leave(world, start, end, "2")
    sent: list[str] = []
    monkeypatch.setattr(outbox, "emit", lambda kind, payload: sent.append(kind))

    def deliver(kind: str, **payload: Any) -> None:
        dispatch_event({"id": str(uuid.uuid4()), "organization_id": str(world.organization_id), "event_type": kind,
                        "payload": payload, "occurred_at": clock.now().isoformat()})  # fmt: skip

    deliver("people.leave_approved", request_id=str(uuid.uuid4()), membership_id=str(world.member_membership_id),
            start=start.isoformat(), end=end.isoformat())  # fmt: skip
    assert sent == ["resourcing.overbooked"]
    deliver("crm.opportunity_lost", opportunity_id=str(world.opportunity_id))
    deliver("delivery.project_closed", project_id=str(world.project_id))
    with tenant_context(world.organization_id):
        assert not Booking.objects.exists()

    # the managers hear about it in their own language
    deliver("resourcing.overbooked", managers=[str(world.owner_membership_id)], name="Nour", week="2027-01-03")
    assert "Nour" in mail.outbox[-1].subject


def test_the_work_of_someone_who_left_can_be_given_to_others(world: World) -> None:
    boss = owner(world)
    b = book(boss, world).json()[0]
    with tenant_context(world.organization_id):
        Membership.objects.filter(id=world.member_membership_id).update(status="left")
    assert cell(boss, world, b["week_start"])["confirmed_minutes"] == 16 * HOUR
    assert codes(book(boss, world)) == [("membership_id", "not_bookable")]  # no new work for them
    moved = send(boss, "PATCH", f"/api/v1/bookings/{b['id']}", {"membership_id": str(world.owner_membership_id)}, 1)
    assert moved.status_code == 200, moved.content
