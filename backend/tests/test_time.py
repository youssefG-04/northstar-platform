"""S1.6a: time entry and weekly timesheets. Rules D-8 (who logs time, and at most 24 hours a day) and N-3 (submitted
weeks are read-only, approved weeks are locked, reopening needs a reason and is audited), SOD-1 on the approvals
engine, the timesheet scopes, actual hours on tasks, the timer and the work week.

The world (tests/support.py): the Owner manages a billable project; the team member is assigned "Hero visual" on it,
and the Owner, as project manager, already logged 90 minutes for them today."""

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from django.test import Client

from contexts.people.domain.calendar import EGYPT_WORK_WEEK, WorkWeek, week_start
from contexts.resourcing.domain.rules import (
    LoggingFacts,
    RuleError,
    check_day_total,
    check_reason,
    elapsed_minutes,
    may_log,
    transition,
)
from contexts.resourcing.models import TimeEntry
from kernel import clock
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world, problem_code
from tests.test_delivery import client_of, member, owner, person, send

pytestmark = pytest.mark.django_db


@pytest.fixture
def world() -> World:
    return build_world("Time")


def week(client: Client, day: date | None = None) -> Any:
    path = "/api/v1/time/week" + (f"?date={day.isoformat()}" if day else "")
    response = client.get(path)
    assert response.status_code == 200, response.content
    return response.json()


def log(client: Client, task_id: Any, day: date, minutes: int, **extra: Any) -> Any:
    return send(client, "PUT", "/api/v1/time/entries",
                {"task_id": str(task_id), "date": day.isoformat(), "minutes": minutes, **extra})  # fmt: skip


def first_day(world: World) -> date:
    """The first day of this week (never in the future)."""
    return date.fromisoformat(week(member(world))["week_start"])


def new_task(world: World, title: str, project_id: Any = None, *, assigned: bool = True) -> str:
    body: dict[str, Any] = {"project_id": str(project_id or world.project_id), "title": title}
    if assigned:
        body["assignee_id"] = str(world.member_membership_id)
    response = send(owner(world), "POST", "/api/v1/tasks", body)
    assert response.status_code == 201, response.content
    return str(response.json()["id"])


def pm_project(world: World) -> tuple[Client, str]:
    """A project manager (the role) managing their own project, with the team member on it."""
    pm_client, pm_id = person(world, "project_manager")
    response = send(owner(world), "POST", "/api/v1/projects",
                    {"name": "Brand refresh", "start_date": clock.now().date().isoformat(),
                     "manager_id": str(pm_id)})  # fmt: skip
    assert response.status_code == 201, response.content
    project_id = str(response.json()["id"])
    added = send(pm_client, "POST", f"/api/v1/projects/{project_id}/members",
                 {"membership_id": str(world.member_membership_id)})  # fmt: skip
    assert added.status_code < 300, added.content
    return pm_client, project_id


def submit(client: Client, sheet: dict[str, Any]) -> Any:
    return send(client, "POST", "/api/v1/time/week/submit", {"week_start": sheet["week_start"]}, sheet["version"])


def inbox_item(client: Client, timesheet_id: Any) -> str:
    found = [r for r in client.get("/api/v1/approvals/inbox").json() if r["subject_id"] == str(timesheet_id)]
    assert len(found) == 1, found
    return str(found[0]["id"])


# pure rules ------------------------------------------------------------------------------------------------------


def test_D_8_logging_facts_and_the_day_limit() -> None:
    assert may_log(LoggingFacts(task_has_assignee=True, actor_is_assignee=True, actor_manages_project=False))
    assert may_log(LoggingFacts(task_has_assignee=True, actor_is_assignee=False, actor_manages_project=True))
    assert not may_log(LoggingFacts(task_has_assignee=True, actor_is_assignee=False, actor_manages_project=False))
    assert not may_log(LoggingFacts(task_has_assignee=False, actor_is_assignee=False, actor_manages_project=True))
    check_day_total(20 * 60, 4 * 60)  # exactly 24 hours is allowed
    with pytest.raises(RuleError, match="day_over_24h"):
        check_day_total(20 * 60, 5 * 60)


def test_N_3_week_states_and_the_reopen_reason() -> None:
    assert transition("open", "submit") == "submitted"
    assert transition("rejected", "submit") == "submitted"
    assert transition("submitted", "recall") == "open"
    assert transition("approved", "reopen") == "open"
    for status, action in (("approved", "submit"), ("approved", "recall"), ("open", "reopen"), ("open", "approve")):
        with pytest.raises(RuleError, match="invalid_transition"):
            transition(status, action)
    with pytest.raises(RuleError, match="reason_required"):
        check_reason("  x ")
    assert check_reason("  Wrong project ") == "Wrong project"


def test_the_week_starts_on_the_work_weeks_first_day() -> None:
    egypt = WorkWeek(date(2000, 1, 1), EGYPT_WORK_WEEK, 480)
    assert week_start(egypt, date(2026, 12, 4)) == date(2026, 11, 29)  # Friday -> the Sunday before
    assert week_start(egypt, date(2026, 11, 29)) == date(2026, 11, 29)
    monday_to_friday = WorkWeek(date(2000, 1, 1), frozenset({0, 1, 2, 3, 4}), 480)
    assert week_start(monday_to_friday, date(2026, 12, 6)) == date(2026, 11, 30)
    assert week_start(None, date(2026, 12, 6)) == date(2026, 11, 30)
    start = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
    assert elapsed_minutes(start, start + timedelta(seconds=61)) == 2
    assert elapsed_minutes(start, start) == 1


# D-8 ---------------------------------------------------------------------------------------------------------------


def test_D_8_time_is_logged_for_the_assignee_by_them_or_their_project_manager(world: World) -> None:
    today = clock.now().date()
    mine = week(member(world))
    assert mine["id"] == str(world.timesheet_id)
    assert [line["minutes"] for line in mine["lines"]] == [90]  # the PM's entry for the member
    assert mine["lines"][0]["billable"] is True  # a billable project's work is billable by default
    assert mine["days"][0]["date"] == mine["week_start"]
    assert len(mine["days"]) == 7
    assert sum(d["working"] for d in mine["days"]) == 5  # Sunday to Thursday

    # the assignee changes their own entry (it replaces the minutes, not adds)
    response = log(member(world), world.task_id, today, 120, note="Moodboard and sketches", billable=False)
    assert response.status_code == 200, response.content
    line = response.json()["lines"][0]
    assert (line["minutes"], line["billable"], line["cells"][0]["note"]) == (120, False, "Moodboard and sketches")

    # a project member who manages other projects sees the task but is not its assignee or its manager
    pm_client, pm_id = person(world, "project_manager")
    assert send(owner(world), "POST", f"/api/v1/projects/{world.project_id}/members",
                {"membership_id": str(pm_id)}).status_code < 300  # fmt: skip
    refused = log(pm_client, world.task_id, today, 30)
    assert refused.status_code == 422, refused.content
    assert refused.json()["errors"] == [{"field": "task_id", "code": "not_assignee"}]
    assert refused.json()["rule"] == "D-8"

    # someone who cannot see the task learns nothing about it
    stranger, _ = person(world, "team_member")
    assert log(stranger, world.task_id, today, 30).status_code == 404
    assert log(stranger, uuid.uuid4(), today, 30).status_code == 404

    # the project's manager logs for the assignee; an unassigned task takes no time
    pm, project_id = pm_project(world)
    task = new_task(world, "Logo grid", project_id)
    logged = log(pm, task, today, 45)
    assert logged.status_code == 200, logged.content
    assert logged.json()["membership_id"] == str(world.member_membership_id)
    added = log(pm, task, today, 15, add=True).json()  # "Log time" adds to the day instead of replacing it
    assert next(line["minutes"] for line in added["lines"] if line["task_id"] == task) == 60
    assert log(pm, task, today, 0, add=True).json()["errors"] == [{"field": "minutes", "code": "invalid_minutes"}]
    loose = new_task(world, "Unassigned", project_id, assigned=False)
    assert log(pm, loose, today, 30).json()["errors"] == [{"field": "task_id", "code": "unassigned"}]

    # a future day, out-of-range minutes
    future = log(member(world), world.task_id, today + timedelta(days=2), 30)
    assert future.json()["errors"] == [{"field": "date", "code": "future_date"}]
    assert log(member(world), world.task_id, today, 24 * 60 + 1).status_code == 422
    assert log(member(world), world.task_id, today, -5).status_code == 422

    # 0 removes the entry
    lines = log(member(world), world.task_id, today, 0).json()["lines"]
    assert [line["task_title"] for line in lines] == ["Logo grid"]
    with tenant_context(world.organization_id):
        assert not TimeEntry.objects.filter(task_id=world.task_id).exists()
        assert AuditEvent.objects.filter(action="resourcing.time.removed").exists()


def test_D_8_a_person_logs_at_most_24_hours_a_day(world: World) -> None:
    day = first_day(world)
    pm, project_id = pm_project(world)
    other = new_task(world, "Storyboard", project_id)
    assert log(member(world), world.task_id, day, 20 * 60).status_code == 200
    over = log(member(world), other, day, 5 * 60)
    assert over.status_code == 422, over.content
    assert over.json()["errors"] == [{"field": "minutes", "code": "day_over_24h"}]
    # the project manager logging for the member meets the same limit
    assert log(pm, other, day, 5 * 60).json()["errors"] == [{"field": "minutes", "code": "day_over_24h"}]
    assert log(member(world), other, day, 4 * 60).status_code == 200  # exactly 24 hours
    sheet = week(member(world), day)
    assert next(d for d in sheet["days"] if d["date"] == day.isoformat())["minutes"] == 24 * 60


def test_time_keeps_the_rates_in_force_and_never_bills_internal_work(world: World) -> None:
    day = first_day(world)
    with tenant_context(world.organization_id):
        entry = TimeEntry.objects.get(task_id=world.task_id)
        assert entry.job_role_id == world.job_role_id
        assert entry.project_id == world.project_id
    internal = send(owner(world), "POST", "/api/v1/projects",
                    {"name": "Agency site", "start_date": day.isoformat()}).json()  # fmt: skip
    send(owner(world), "POST", f"/api/v1/projects/{internal['id']}/members",
         {"membership_id": str(world.member_membership_id)})  # fmt: skip
    body = {"project_id": internal["id"], "title": "Homepage copy", "assignee_id": str(world.member_membership_id)}
    task = send(owner(world), "POST", "/api/v1/tasks", body).json()
    line = next(
        line
        for line in log(member(world), task["id"], day, 60, billable=True).json()["lines"]
        if line["task_id"] == task["id"]
    )
    assert (line["billable"], line["can_bill"]) == (False, False)


# N-3, SOD-1 --------------------------------------------------------------------------------------------------------


def test_N_3_submitted_weeks_are_read_only_and_approved_weeks_locked(world: World) -> None:
    today = clock.now().date()
    pm, project_id = pm_project(world)
    pm_task = new_task(world, "Pitch deck", project_id)
    sheet = week(member(world))
    assert (sheet["can_submit"], sheet["status"]) == (True, "open")
    assert (
        send(member(world), "POST", "/api/v1/time/week/submit", {"week_start": sheet["week_start"]}).status_code == 428
    )
    stale = send(member(world), "POST", "/api/v1/time/week/submit", {"week_start": sheet["week_start"]}, 99)
    assert stale.status_code == 412

    submitted = submit(member(world), sheet)
    assert submitted.status_code == 200, submitted.content
    sheet = submitted.json()
    assert (sheet["status"], sheet["can_edit"], sheet["can_recall"]) == ("submitted", False, True)
    locked = log(member(world), world.task_id, today, 30)
    assert (locked.status_code, problem_code(locked), locked.json()["rule"]) == (409, "state.invalid_transition", "N-3")
    assert problem_code(log(pm, pm_task, today, 30)) == "state.invalid_transition"  # the PM too

    # recall before the decision, then submit again
    recalled = send(member(world), "POST", f"/api/v1/timesheets/{sheet['id']}/recall", None, sheet["version"])
    assert recalled.json()["status"] == "open"
    assert log(member(world), world.task_id, today, 100).status_code == 200
    sheet = submit(member(world), week(member(world))).json()

    # SOD-1: the member cannot approve their own week (nor would their grants allow it); the Owner can
    assert inbox_item(owner(world), sheet["id"])
    assert [r for r in member(world).get("/api/v1/approvals/inbox").json() if r["subject_id"] == sheet["id"]] == []
    viewed = owner(world).get(f"/api/v1/timesheets/{sheet['id']}").json()
    assert (viewed["can_decide"], viewed["approval_id"] is not None, viewed["total_minutes"]) == (True, True, 100)
    rejected = send(owner(world), "POST", f"/api/v1/approvals/{viewed['approval_id']}/decide", {"decision": "reject"})
    assert rejected.status_code == 422  # sending a week back needs a comment
    send(owner(world), "POST", f"/api/v1/approvals/{viewed['approval_id']}/decide",
         {"decision": "reject", "comment": "Split the hours by day"})  # fmt: skip
    sheet = week(member(world))
    assert (sheet["status"], sheet["decision_comment"], sheet["can_edit"]) == ("rejected", "Split the hours by day",
                                                                                True)  # fmt: skip
    assert log(member(world), world.task_id, today, 90).status_code == 200  # a rejected week is editable
    sheet = submit(member(world), week(member(world))).json()
    approval = inbox_item(owner(world), sheet["id"])
    assert (
        send(owner(world), "POST", f"/api/v1/approvals/{approval}/decide", {"decision": "approve"}).status_code == 200
    )

    # approved: locked for everyone; recall refused
    sheet = week(member(world))
    assert (sheet["status"], sheet["can_edit"], sheet["can_recall"], sheet["decided_by_name"] != "") == (
        "approved", False, False, True)  # fmt: skip
    assert problem_code(log(member(world), world.task_id, today, 30)) == "state.invalid_transition"
    again = send(member(world), "POST", f"/api/v1/timesheets/{sheet['id']}/recall", None, sheet["version"])
    assert problem_code(again) == "state.invalid_transition"
    with tenant_context(world.organization_id):
        entry = TimeEntry.objects.get(task_id=world.task_id)
        assert entry.minutes == 90

    # reopening: by an approver only, with a reason, audited
    no_reason = send(
        owner(world), "POST", f"/api/v1/timesheets/{sheet['id']}/reopen", {"reason": " "}, sheet["version"]
    )
    assert no_reason.json()["errors"] == [{"field": "reason", "code": "reason_required"}]
    by_member = send(member(world), "POST", f"/api/v1/timesheets/{sheet['id']}/reopen", {"reason": "Mine"}, 1)
    assert by_member.status_code == 403  # no time:approve
    reopened = send(owner(world), "POST", f"/api/v1/timesheets/{sheet['id']}/reopen",
                    {"reason": "Hours belong to the next sprint"}, sheet["version"])  # fmt: skip
    assert reopened.status_code == 200, reopened.content
    assert (reopened.json()["status"], reopened.json()["reopen_reason"]) == ("open", "Hours belong to the next sprint")
    with tenant_context(world.organization_id):
        event = AuditEvent.objects.get(action="resourcing.timesheet.reopened", target_id=sheet["id"])
        assert event.changes == {"reason": "Hours belong to the next sprint"}
    assert log(member(world), world.task_id, today, 30).status_code == 200


def test_an_empty_week_can_be_submitted_and_future_weeks_cannot(world: World) -> None:
    lead_client, _ = person(world, "team_lead")
    empty = week(lead_client)
    assert (empty["id"], empty["version"], empty["lines"]) == (None, 0, [])
    sent = submit(lead_client, empty)
    assert sent.status_code == 200, sent.content
    assert sent.json()["status"] == "submitted"
    later = (date.fromisoformat(empty["week_start"]) + timedelta(days=14)).isoformat()
    future = send(lead_client, "POST", "/api/v1/time/week/submit", {"week_start": later}, 0)
    assert future.json()["errors"] == [{"field": "week_start", "code": "future_week"}]


# scopes ------------------------------------------------------------------------------------------------------------


def test_timesheets_are_visible_to_leaders_and_managers_of_the_work_only(world: World) -> None:
    sheet_id = str(world.timesheet_id)
    # the co-owner leads the member's team (Owner: everything); a team lead leading another team sees nothing
    assert sheet_id in [
        r["id"] for r in client_of(world, world.co_owner_membership_id).get("/api/v1/timesheets").json()
    ]
    other_lead, _ = person(world, "team_lead")
    assert other_lead.get(f"/api/v1/timesheets/{sheet_id}").status_code == 404
    assert other_lead.get("/api/v1/timesheets").json() == []
    # a project manager sees weeks with time on the projects they manage, not on projects they only belong to
    pm_client, pm_id = person(world, "project_manager")
    send(owner(world), "POST", f"/api/v1/projects/{world.project_id}/members", {"membership_id": str(pm_id)})
    assert pm_client.get(f"/api/v1/timesheets/{sheet_id}").status_code == 404
    # the member sees their own week, and no one else's
    assert member(world).get(f"/api/v1/timesheets/{sheet_id}").json()["can_submit"] is True
    stranger, _ = person(world, "team_member")
    assert stranger.get(f"/api/v1/timesheets/{sheet_id}").status_code == 404
    rows = owner(world).get("/api/v1/timesheets?filter[status]=open").json()
    assert [r["total_minutes"] for r in rows if r["id"] == sheet_id] == [90]


# actual hours and the timer -------------------------------------------------------------------------------------


def test_actual_hours_and_the_timer(world: World) -> None:
    today = clock.now().date()
    totals = owner(world).get(f"/api/v1/time/tasks/{world.task_id}").json()
    assert (totals["minutes"], totals["billable_minutes"], totals["approved_minutes"]) == (90, 90, 0)
    assert [p["minutes"] for p in totals["people"]] == [90]
    stranger, _ = person(world, "team_member")
    assert stranger.get(f"/api/v1/time/tasks/{world.task_id}").status_code == 404

    started = datetime.now(UTC)
    frozen = clock.FrozenClock(started)
    with clock.use_clock(frozen):
        running = send(member(world), "POST", "/api/v1/time/timer", {"task_id": str(world.task_id)})
        assert running.json()["timer"]["task_id"] == str(world.task_id)
        assert member(world).get("/api/v1/time/timer").json()["timer"] is not None
        frozen.advance(timedelta(minutes=25, seconds=10))
        stopped = send(member(world), "POST", "/api/v1/time/timer/stop", {})
        assert stopped.json() == {"timer": None}
    assert member(world).get("/api/v1/time/timer").json() == {"timer": None}
    line = week(member(world), today)["lines"][0]
    assert line["minutes"] == 90 + 26  # added to today's entry, rounded up to the minute

    # the timer is personal: the PM cannot run one on the member's task; discarding saves nothing
    pm, project_id = pm_project(world)
    pm_task = new_task(world, "Pitch deck", project_id)
    refused = send(pm, "POST", "/api/v1/time/timer", {"task_id": pm_task})
    assert refused.json()["errors"] == [{"field": "task_id", "code": "not_assignee"}]
    send(member(world), "POST", "/api/v1/time/timer", {"task_id": str(world.task_id)})
    assert send(member(world), "POST", "/api/v1/time/timer/stop", {"discard": True}).status_code == 200
    assert week(member(world), today)["lines"][0]["minutes"] == 116
    nothing = send(member(world), "POST", "/api/v1/time/timer/stop", {})
    assert problem_code(nothing) == "state.invalid_transition"


def test_week_shows_capacity_leave_and_task_options(world: World) -> None:
    sheet = week(member(world))
    assert sheet["capacity_minutes"] >= 0
    assert sheet["leave_minutes"] >= 0
    other = new_task(world, "Banner set")
    options = [o["task_id"] for o in week(member(world))["options"]]
    assert other in options
    assert str(world.task_id) not in options  # already a line
    assert json.loads(json.dumps(sheet["days"]))[0]["leave"] in ("", "full", "half")


def test_logged_time_stays_correctable_after_the_task_is_reassigned(world: World) -> None:
    today = clock.now().date()
    pm, project_id = pm_project(world)
    other_client, other_id = person(world, "team_member")
    send(pm, "POST", f"/api/v1/projects/{project_id}/members", {"membership_id": str(other_id)})
    task = new_task(world, "Press kit", project_id)
    assert log(member(world), task, today, 60, own=True).status_code == 200
    version = owner(world).get(f"/api/v1/tasks/{task}").json()["version"]
    moved = send(owner(world), "PATCH", f"/api/v1/tasks/{task}", {"assignee_id": str(other_id)}, version)
    assert moved.status_code == 200, moved.content

    more = log(member(world), task, today, 90, own=True)
    assert more.json()["errors"] == [{"field": "task_id", "code": "not_assignee"}]
    assert log(member(world), task, today, 15, own=True, add=True).status_code == 422
    assert log(member(world), task, today, 30, own=True).status_code == 200
    assert log(member(world), task, today, 0, own=True).status_code == 200
    assert log(member(world), task, today, 30, own=True).status_code >= 400  # nothing left to correct
    with tenant_context(world.organization_id):
        event = AuditEvent.objects.get(action="resourcing.time.removed")
        assert uuid.UUID(event.target_id)

    # the project manager's own grid never writes a colleague's time; "Log time" goes to the new assignee
    assert log(pm, task, today, 30, own=True).status_code == 422
    assert log(pm, task, today, 30).json()["membership_id"] == str(other_id)
    assert week(other_client)["total_minutes"] == 30


def test_logging_for_someone_does_not_reveal_their_week(world: World) -> None:
    """An account manager running an internal project logs for its people without reading their weeks (scope C)."""
    today = clock.now().date()
    manager, manager_id = person(world, "account_manager")
    body = {"name": "Office move", "start_date": today.isoformat(), "manager_id": str(manager_id)}
    project = send(owner(world), "POST", "/api/v1/projects", body).json()
    send(owner(world), "POST", f"/api/v1/projects/{project['id']}/members",
         {"membership_id": str(world.member_membership_id)})  # fmt: skip
    task = new_task(world, "Label boxes", project["id"])
    logged = log(manager, task, today, 45)
    assert logged.status_code == 200, logged.content
    view = logged.json()
    assert [line["task_title"] for line in view["lines"]] == ["Label boxes"]  # not "Hero visual", logged the same day
    assert (view["total_minutes"], view["capacity_minutes"], view["leave_minutes"]) == (45, 0, 0)
    assert manager.get(f"/api/v1/timesheets/{view['id']}").status_code == 404


def test_a_timer_can_be_discarded_when_its_week_was_submitted(world: World) -> None:
    send(member(world), "POST", "/api/v1/time/timer", {"task_id": str(world.task_id)})
    assert submit(member(world), week(member(world))).status_code == 200
    assert problem_code(send(member(world), "POST", "/api/v1/time/timer/stop", {})) == "state.invalid_transition"
    assert member(world).get("/api/v1/time/timer").json()["timer"] is not None  # nothing lost by the refusal
    assert send(member(world), "POST", "/api/v1/time/timer/stop", {"discard": True}).status_code == 200
    assert member(world).get("/api/v1/time/timer").json() == {"timer": None}


def test_a_timer_is_saved_on_the_persons_own_day(world: World) -> None:
    """At 23:05 UTC it is already tomorrow in Cairo."""
    late = clock.now().replace(hour=23, minute=5)
    tomorrow = late.date() + timedelta(days=1)
    body = {"today": tomorrow.isoformat()}
    with clock.use_clock(clock.FrozenClock(late)):
        send(member(world), "POST", "/api/v1/time/timer", {"task_id": str(world.task_id), **body})
        stopped = send(member(world), "POST", "/api/v1/time/timer/stop", body)
    assert stopped.status_code == 200, stopped.content
    with tenant_context(world.organization_id):
        assert TimeEntry.objects.get(task_id=world.task_id, date=tomorrow).minutes == 1
