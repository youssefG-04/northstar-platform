"""S1.11 part 2: the assistant's proposals (FR-AI-01; SOD-6; AI_GOVERNANCE §4).

A write tool never changes anything when the model calls it: its dry run passes through the owning service and is
rolled back. What it would change is kept as a proposal, which only the person who asked confirms, within 24 hours,
with their own rights, on the record as it was. The model is scripted: no test needs a model or the network.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from contexts.ai.application import assistant, tools
from contexts.ai.domain.messages import Completion, ToolCall
from contexts.ai.infrastructure.models import Proposal, ToolCallLog
from contexts.ai.infrastructure.providers import ScriptedProvider
from contexts.crm.models import Activity
from contexts.delivery.models import Task
from contexts.expenses.models import Expense
from contexts.resourcing.models import Booking
from kernel import clock
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world, problem_code
from tests.test_ai import ASK, call, reply, turn_on
from tests.test_delivery import as_owner, member, owner, send

pytestmark = pytest.mark.django_db
PROPOSALS = "/api/v1/ai/proposals"


@pytest.fixture(autouse=True)
def scripted() -> Iterator[type[ScriptedProvider]]:
    ScriptedProvider.reset()
    yield ScriptedProvider
    ScriptedProvider.reset()


@pytest.fixture
def world() -> World:
    return build_world("AI proposals")


def ask(world: World, client: Any = None) -> dict[str, Any]:
    response = send(client or owner(world), "POST", ASK, {"question": "Please do it.", "language": "en"})
    assert response.status_code == 201, response.content
    return dict(response.json())


def told(scripted: Any, index: int = 1) -> dict[str, Any]:
    """What the model was told about its first tool call."""
    return dict(json.loads(scripted.requests[index].messages[-1].text))


def give_second_task(world: World, **changes: Any) -> Any:
    arguments = {"task_id": str(world.second_task_id), "assignee_id": "", "priority": "", "due_date": "", **changes}
    return call("change_task", **arguments)


def test_SOD_6_a_write_tool_prepares_a_proposal_and_changes_nothing(world: World, scripted: Any) -> None:
    turn_on(world)
    scripted.queue.extend([
        give_second_task(world, assignee_id=str(world.member_membership_id), priority="high"),
        reply(facts=[{"text": "I prepared giving the copy review to your designer, at high priority.",
                      "sources": ["S1"]}]),
    ])  # fmt: skip
    turn = ask(world)
    result = told(scripted)
    assert result["ok"]
    assert "nothing has changed" in result["data"]["proposal"]
    with tenant_context(world.organization_id):
        task = Task.objects.get(id=world.second_task_id)
        assert (task.assignee_id, task.priority, task.version) == (None, "medium", 1)
        assert not AuditEvent.objects.filter(action="delivery.task.updated").exists()
        assert ToolCallLog.objects.get(source="S1").outcome == "proposed"

    [proposal] = turn["proposals"]
    assert (proposal["tool"], proposal["status"], proposal["subject"]) == ("change_task", "proposed", task.title)
    changes = {c["field"]: (c["kind"], c["before"], c["after"]) for c in proposal["changes"]}
    assert changes.keys() == {"assignee", "priority"}
    assert changes["priority"] == ("priority", "medium", "high")
    assert changes["assignee"][1] == ""
    assert turn["answer"]["facts"][0]["sources"] == ["S1"]

    done = send(owner(world), "POST", f"{PROPOSALS}/{proposal['id']}/confirm")
    assert done.status_code == 200, done.content
    assert (done.json()["status"], done.json()["link"]) == ("done", f"/tasks/{world.second_task_id}")
    with tenant_context(world.organization_id):
        task.refresh_from_db()
        assert (task.assignee_id, task.priority) == (world.member_membership_id, "high")
        event = AuditEvent.objects.get(action="ai.proposal_confirmed")
        assert event.changes == {"tool": "change_task", "status": "done", "error": ""}
        assert AuditEvent.objects.get(action="delivery.task.updated").actor_id == event.actor_id
    again = send(owner(world), "POST", f"{PROPOSALS}/{proposal['id']}/confirm")
    assert (again.status_code, problem_code(again)) == (409, "ai.proposal_decided")
    shown = owner(world).get(f"{ASK}/{turn['conversation_id']}").json()
    assert shown["turns"][0]["proposals"][0]["status"] == "done"


def test_SOD_6_only_the_person_who_asked_confirms_it_within_a_day(world: World, scripted: Any) -> None:
    turn_on(world)
    scripted.queue.extend([give_second_task(world, priority="urgent"), reply()])
    proposal = ask(world)["proposals"][0]
    path = f"{PROPOSALS}/{proposal['id']}"
    assert send(member(world), "POST", f"{path}/confirm").status_code == 404
    assert send(member(world), "POST", f"{path}/dismiss").status_code == 404
    with tenant_context(world.organization_id):
        Proposal.objects.filter(id=proposal["id"]).update(created_at=clock.now() - timedelta(hours=24, minutes=1))
    expired = send(owner(world), "POST", f"{path}/confirm")
    assert (expired.status_code, problem_code(expired)) == (409, "ai.proposal_expired")
    with tenant_context(world.organization_id):
        assert Task.objects.get(id=world.second_task_id).priority == "medium"
        Proposal.objects.filter(id=proposal["id"]).update(created_at=clock.now())
    dismissed = send(owner(world), "POST", f"{path}/dismiss")
    assert dismissed.json()["status"] == "dismissed"
    assert send(owner(world), "POST", f"{path}/confirm").status_code == 409
    with tenant_context(world.organization_id):
        assert Task.objects.get(id=world.second_task_id).priority == "medium"
        assert AuditEvent.objects.filter(action="ai.proposal_dismissed").count() == 1


def test_a_record_changed_since_is_not_overwritten(world: World, scripted: Any) -> None:
    turn_on(world)
    scripted.queue.extend([give_second_task(world, priority="urgent"), reply()])
    proposal = ask(world)["proposals"][0]
    task_path = f"/api/v1/tasks/{world.second_task_id}"
    assert send(owner(world), "PATCH", task_path, {"priority": "low"}, version='"1"').status_code == 200
    failed = send(owner(world), "POST", f"{PROPOSALS}/{proposal['id']}/confirm")
    assert failed.status_code == 200
    assert (failed.json()["status"], failed.json()["error"]) == ("failed", "changed")
    with tenant_context(world.organization_id):
        assert Task.objects.get(id=world.second_task_id).priority == "low"


def test_SOD_6_a_confirmation_is_checked_against_the_policy_as_it_is_then(
    world: World, scripted: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    turn_on(world)
    scripted.queue.extend([give_second_task(world, priority="urgent"), reply()])
    proposal = ask(world)["proposals"][0]
    # since it was prepared, the policy no longer lets its person make this change
    restricted = replace(tools.REGISTRY["change_task"], permissions=("delivery.tasks:nobody",))
    monkeypatch.setitem(tools.REGISTRY, "change_task", restricted)
    response = send(owner(world), "POST", f"{PROPOSALS}/{proposal['id']}/confirm")
    assert response.status_code == 200, response.content
    assert (response.json()["status"], response.json()["error"]) == ("failed", "forbidden")
    with tenant_context(world.organization_id):
        assert Task.objects.get(id=world.second_task_id).priority == "medium"
        assert not AuditEvent.objects.filter(action="delivery.task.updated").exists()


def test_the_kill_switch_stops_confirmations(world: World, scripted: Any, settings: Any) -> None:
    turn_on(world)
    scripted.queue.extend([give_second_task(world, priority="urgent"), reply()])
    proposal = ask(world)["proposals"][0]
    settings.NS_AI_OFF = True
    response = send(owner(world), "POST", f"{PROPOSALS}/{proposal['id']}/confirm")
    assert (response.status_code, problem_code(response)) == (409, "ai.off")


def test_a_refused_change_is_explained_and_not_proposed(world: World, scripted: Any) -> None:
    turn_on(world)
    scripted.queue.extend([
        call("change_task", task_id=str(world.task_id), assignee_id=str(world.owner_membership_id), priority="",
             due_date=""),  # the hero visual has a deliverable: it stays with its designer (D-2)
        reply(),
    ])  # fmt: skip
    turn = ask(world)
    assert told(scripted) == {
        "source": "S1", "tool": "change_task", "ok": False, "error": "invalid: assignee_id task_has_deliverables",
    }  # fmt: skip
    assert turn["proposals"] == []

    scripted.reset()
    scripted.queue.extend([give_second_task(world), reply()])
    ask(world)
    assert told(scripted)["error"] == "invalid: task_id nothing_to_change"

    scripted.reset()
    scripted.queue.extend([give_second_task(world, priority="medium"), reply()])  # it is medium already
    ask(world)
    assert told(scripted)["error"] == "invalid: nothing would change"


def test_write_tools_are_offered_only_with_the_permission(world: World, scripted: Any) -> None:
    turn_on(world)
    ask(world, member(world))
    offered = {t.name for t in scripted.requests[0].tools}
    assert {"change_task", "draft_expense"} <= offered
    assert not {"create_task", "move_booking", "plan_follow_up"} & offered
    scripted.reset()
    scripted.queue.extend([call("move_booking", booking_id=str(world.booking_id), week_of="", person_id="", hours=2),
                           reply()])  # fmt: skip
    turn = ask(world, member(world))
    assert told(scripted)["error"] == "forbidden"
    assert turn["proposals"] == []
    names = {t.name for t in tools.REGISTRY.values() if t.writes}
    assert names == {"change_task", "create_task", "move_booking", "draft_expense", "plan_follow_up"}
    assert not names & tools.FORBIDDEN


def test_each_write_tool_works_through_its_own_service(world: World, scripted: Any) -> None:
    turn_on(world)
    in_a_week = (clock.now() + timedelta(days=7)).date()
    scripted.queue.extend([
        call("create_task", title="Brief the photographer", project_id=str(world.project_id),
             assignee_id=str(world.member_membership_id), priority="", due_date=in_a_week.isoformat()),
        call("move_booking", booking_id=str(world.booking_id), week_of="", person_id="", hours=4),
        call("draft_expense", description="Taxi to the shoot", category="travel",
             spent_on=clock.now().date().isoformat(), amount="85.50", currency="EGP", project_id=""),
        call("plan_follow_up", kind="call", subject="Renewal call", due_at=f"{in_a_week.isoformat()}T10:00+02:00",
             notes="Ask about next quarter.", company_id=str(world.company_id), opportunity_id=""),
        reply(),
    ])  # fmt: skip
    turn = ask(world)
    assert [p["tool"] for p in turn["proposals"]] == ["create_task", "move_booking", "draft_expense", "plan_follow_up"]
    moved = {c["field"]: (c["before"], c["after"]) for c in turn["proposals"][1]["changes"]}
    assert moved == {"hours": ("8", "4")}
    expense = {c["field"]: c["after"] for c in turn["proposals"][2]["changes"]}
    assert expense["amount"] == "85.50 EGP"
    with tenant_context(world.organization_id):
        tasks_before, expenses_before = Task.objects.count(), Expense.objects.count()
        activities_before = Activity.objects.count()
        assert Booking.objects.get(id=world.booking_id).minutes == 480

    for p in turn["proposals"]:
        response = send(owner(world), "POST", f"{PROPOSALS}/{p['id']}/confirm")
        assert response.json()["status"] == "done", (p["tool"], response.json())
    with tenant_context(world.organization_id):
        new = Task.objects.get(title="Brief the photographer")
        assert (new.assignee_id, new.due_date, new.status) == (world.member_membership_id, in_a_week, "to_do")
        assert Task.objects.count() == tasks_before + 1
        assert Booking.objects.get(id=world.booking_id).minutes == 240
        draft = Expense.objects.get(description="Taxi to the shoot")
        assert (draft.status, draft.amount_minor) == ("draft", 8550)
        assert Expense.objects.count() == expenses_before + 1
        assert Activity.objects.count() == activities_before + 1
        assert Activity.objects.get(subject="Renewal call").company_id == world.company_id


def test_at_most_five_proposals_for_one_question(world: World, scripted: Any) -> None:
    turn_on(world)
    priorities = ("low", "high", "urgent", "low", "high", "urgent")
    many = tuple(
        ToolCall(id=f"c{i}", name="change_task", arguments=give_second_task(world, priority=p).tool_calls[0].arguments)
        for i, p in enumerate(priorities)
    )
    scripted.queue.extend([Completion(text="", tool_calls=many, stop="tool_use"), reply()])
    turn = ask(world)
    assert len(turn["proposals"]) == assistant.MAX_PROPOSALS
    last = json.loads(scripted.requests[1].messages[-1].text)
    assert last["error"].startswith("limit")


def test_the_read_tools_give_the_ids_a_proposal_needs(world: World) -> None:
    """A proposal names its record by id, taken from a read tool's result, never guessed."""
    with as_owner(world) as actor:
        rows = {
            "tasks": tools.REGISTRY["tasks"].handler(actor, whose="all", status="", due_within_days=0, text="")[
                "tasks"
            ],
            "clients": tools.REGISTRY["clients"].handler(actor, text="")["clients"],
            "deals": tools.REGISTRY["deals"].handler(actor, outcome="open", text="")["deals"],
            "people": tools.REGISTRY["people"].handler(actor, text="")["people"],
            "projects": tools.REGISTRY["projects"].handler(actor, status="", text="")["projects"],
            "bookings": tools.REGISTRY["bookings"].handler(actor, week_of="", text="")["bookings"],
        }
    for name, found in rows.items():
        assert found, name
        assert all(re.fullmatch(tools.ID, row["id"]) for row in found), name
    assert str(world.second_task_id) in {t["id"] for t in rows["tasks"]}
    assert str(world.booking_id) in {b["id"] for b in rows["bookings"]}
