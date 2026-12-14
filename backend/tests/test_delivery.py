"""S1.5a: projects, tasks, deliverables and campaigns. Rules L-11, L-12, D-1 to D-7, D-9 and D-10 (D-8 is time
tracking, S1.6), the P scope ("assigned projects") across contexts, templates and the review database backstop.

The world: the Owner manages a billable project of the Delta client (on its approved agreement); the team member is
on it, with an assigned task and a deliverable; the co-owner leads the member's team."""

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.test import Client

from contexts.delivery.domain.rules import (
    AssignmentFacts,
    FieldSpec,
    RuleError,
    check_campaign,
    check_transition,
    creates_cycle,
    may_assign,
    missing_fields,
    open_prerequisites,
)
from contexts.delivery.models import DeliverableVersion, Task
from contexts.iam.models import Identity, Membership
from contexts.iam.policy import Actor, load_actor
from contexts.org.application import commands as org_commands
from kernel import clock
from kernel.tenancy import tenant_context
from tests.support import World, add_member, build_world, problem_code, sign_in

pytestmark = pytest.mark.django_db


def send(client: Client, method: str, path: str, body: dict[str, Any] | None = None, version: Any = None) -> Any:
    headers = {"If-Match": str(version)} if version is not None else None
    return client.generic(method, path, json.dumps(body) if body is not None else "", content_type="application/json",
                          headers=headers)  # fmt: skip


@pytest.fixture
def world() -> World:
    return build_world("Delivery")


def client_of(world: World, membership_id: uuid.UUID) -> Client:
    with tenant_context(world.organization_id):
        identity = Identity.objects.get(id=Membership.objects.get(id=membership_id).identity_id)
    return sign_in(Client(), identity, membership_id, world.organization_id)


def owner(world: World) -> Client:
    return client_of(world, world.owner_membership_id)


def lead(world: World) -> Client:
    """The co-owner, who leads the team member's team."""
    return client_of(world, world.co_owner_membership_id)


def member(world: World) -> Client:
    return client_of(world, world.member_membership_id)


def person(world: World, role: str) -> tuple[Client, uuid.UUID]:
    identity, membership_id = add_member(world.organization_id, role)
    return sign_in(Client(), identity, membership_id, world.organization_id), membership_id


@contextmanager
def as_owner(world: World) -> Iterator[Actor]:
    with tenant_context(world.organization_id):
        yield load_actor(Membership.objects.get(id=world.owner_membership_id), mfa_enabled=True)


def etag(response: Any) -> str:
    return str(response["ETag"])


def internal_project(client: Client, **extra: Any) -> dict[str, Any]:
    response = send(client, "POST", "/api/v1/projects",
                    {"name": "Internal site", "start_date": clock.now().date().isoformat(), **extra})  # fmt: skip
    assert response.status_code == 201, response.content
    return dict(response.json())


def task_of(client: Client, task_id: Any) -> Any:
    return client.get(f"/api/v1/tasks/{task_id}")


def to_status(client: Client, task_id: Any, status: str) -> Any:
    return send(client, "POST", f"/api/v1/tasks/{task_id}/status", {"status": status},
                etag(task_of(client, task_id)))  # fmt: skip


def quality_request(client: Client, task_id: Any) -> str:
    """The pending quality approval of a task, as its approver sees it in the inbox."""
    found = [r for r in client.get("/api/v1/approvals/inbox").json() if r["subject_id"] == str(task_id)]
    assert len(found) == 1, found
    return str(found[0]["id"])


def review_request(client: Client, deliverable_id: Any) -> str:
    found = [r for r in client.get("/api/v1/approvals/inbox").json() if r["subject_id"] == str(deliverable_id)]
    assert len(found) == 1, found
    return str(found[0]["id"])


# pure rules ------------------------------------------------------------------------------------------------------


def test_D_4_cycles_are_found_through_any_path() -> None:
    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    edges = {b: [c], c: [a]}  # b -> c -> a
    assert creates_cycle(a, b, edges)  # a -> b would close the loop
    assert creates_cycle(a, a, {})
    assert not creates_cycle(b, a, edges)
    assert open_prerequisites({a: "done", b: "in_progress", c: "cancelled"}, [a, b, c]) == [b]


def test_D_5_done_is_reached_only_through_the_quality_approval() -> None:
    with pytest.raises(RuleError, match="quality_approval_required"):
        check_transition("in_review", "done")
    with pytest.raises(RuleError, match="invalid_transition"):
        check_transition("backlog", "in_review")
    check_transition("in_progress", "in_review")


def test_D_1_assignment_facts_are_team_first() -> None:
    base = {"organization_wide": False, "is_project_manager": False, "assignee_is_project_member": False,
            "assignee_in_led_units": False, "assigner_is_assignee": False}  # fmt: skip
    assert not may_assign(AssignmentFacts(**base))
    assert may_assign(AssignmentFacts(**{**base, "assignee_in_led_units": True}))
    assert may_assign(AssignmentFacts(**{**base, "is_project_manager": True, "assignee_is_project_member": True}))
    assert not may_assign(AssignmentFacts(**{**base, "is_project_manager": True}))  # not on the project
    assert may_assign(AssignmentFacts(**{**base, "organization_wide": True}))


def test_D_7_required_fields_are_named() -> None:
    specs = [FieldSpec("caption", "text", True), FieldSpec("notes", "long_text", False)]
    assert missing_fields(specs, {"caption": "", "notes": ""}) == ["caption"]
    assert missing_fields(specs, {"caption": "Hello"}) == []


def test_D_10_an_overdue_active_campaign_needs_a_reason() -> None:
    today = date(2027, 3, 1)
    with pytest.raises(RuleError, match="extension_reason_required"):
        check_campaign("active", today - timedelta(days=1), today, "  ")
    check_campaign("active", today - timedelta(days=1), today, "Client extended the flight")
    check_campaign("ended", today - timedelta(days=1), today, "")
    check_campaign("active", today, today, "")


# L-11 ------------------------------------------------------------------------------------------------------------


def test_L_11_a_billable_project_needs_an_approved_agreement_of_the_same_client(world: World) -> None:
    from contexts.commercial.application import agreements

    client = owner(world)
    today = clock.now().date().isoformat()
    base = {"name": "Campaign", "start_date": today, "billable": True}
    cases = [
        ({"company_id": str(world.client_id)}, "agreement_required"),
        ({"company_id": str(world.company_id), "agreement_id": str(world.agreement_id)},
         "agreement_of_another_client"),
    ]  # fmt: skip
    with as_owner(world) as actor:  # a draft agreement of the Nile Foods client, from its (now won) deal
        draft = agreements.from_opportunity(actor, world.opportunity_id, kind="fixed", confirm_won=True)
    cases.append(({"company_id": str(world.company_id), "agreement_id": str(draft.id)}, "agreement_not_approved"))
    for extra, code in cases:
        response = send(client, "POST", "/api/v1/projects", {**base, **extra})
        assert response.status_code == 422, (extra, response.content)
        assert {"field": "agreement_id", "code": code} in response.json()["errors"]

    created = send(client, "POST", "/api/v1/projects",
                   {**base, "company_id": str(world.client_id), "agreement_id": str(world.agreement_id)})  # fmt: skip
    assert created.status_code == 201, created.content
    body = created.json()
    assert body["billable"] is True
    assert body["agreement_id"] == str(world.agreement_id)
    assert body["number"].startswith(f"PJ-{clock.now().year}-")
    assert created["Location"] == f"/api/v1/projects/{body['id']}"
    # an internal project needs no client and no agreement
    assert internal_project(client)["billable"] is False


def test_projects_start_from_a_template_with_dated_tasks_and_milestones(world: World) -> None:
    client = owner(world)
    project = client.get(f"/api/v1/projects/{world.project_id}").json()
    assert [p["name_en"] for p in project["phases"]] == ["Plan"]
    assert [m["title"] for m in project["milestones"]] == ["Go live"]
    start = date.fromisoformat(project["start_date"])
    assert project["milestones"][0]["due_date"] == (start + timedelta(days=20)).isoformat()
    kickoff = [t for t in client.get(f"/api/v1/tasks?filter[project_id]={world.project_id}").json()
               if t["title"] == "Kickoff"]  # fmt: skip
    assert len(kickoff) == 1
    assert kickoff[0]["phase_id"] == project["phases"][0]["id"]
    assert (kickoff[0]["start_date"], kickoff[0]["due_date"]) == (start.isoformat(),
                                                                   (start + timedelta(days=1)).isoformat())  # fmt: skip
    assert kickoff[0]["estimate_minutes"] == 120
    assert kickoff[0]["job_role_id"] == str(world.job_role_id)


def test_a_template_gives_its_titles_in_the_language_the_project_is_created_in(world: World) -> None:
    client = owner(world)
    template = send(client, "POST", "/api/v1/project-templates", {
        "name_en": "Launch", "name_ar": "إطلاق",
        "phases": [{"name_en": "Plan", "name_ar": "التخطيط", "tasks": [
            {"title_en": "Kickoff", "title_ar": "اجتماع البدء", "offset_days": 0, "duration_days": 1},
            {"title_en": "Brief", "offset_days": 0, "duration_days": 1},  # no Arabic title: the English one
        ]}],
        "milestones": [{"title_en": "Go live", "title_ar": "الإطلاق", "offset_days": 5}],
    })  # fmt: skip
    assert template.status_code == 201, template.content

    def created_in(language: str) -> tuple[list[str], list[str]]:
        body = {"name": f"Site {language}", "start_date": clock.now().date().isoformat(),
                "template_id": template.json()["id"]}  # fmt: skip
        response = client.post("/api/v1/projects", json.dumps(body), content_type="application/json",
                               headers={"Accept-Language": language})  # fmt: skip
        assert response.status_code == 201, response.content
        project = response.json()
        tasks = client.get(f"/api/v1/tasks?filter[project_id]={project['id']}").json()
        return sorted(t["title"] for t in tasks), [m["title"] for m in project["milestones"]]

    assert created_in("ar") == (["Brief", "اجتماع البدء"], ["الإطلاق"])
    assert created_in("en") == (["Brief", "Kickoff"], ["Go live"])


def test_the_budget_compares_planned_estimates_and_shows_cost_only_with_COST(world: World) -> None:
    client = owner(world)
    response = send(client, "PUT", f"/api/v1/projects/{world.project_id}/budget",
                    {"lines": [{"job_role_id": str(world.job_role_id), "minutes": 900}]})  # fmt: skip
    assert response.status_code == 200, response.content
    (line,) = response.json()["budget"]
    assert line["minutes"] == 900
    assert line["planned_minutes"] == 120 + 240  # the template's kickoff and the hero visual
    ops, _ = person(world, "operations_manager")  # manages projects organization-wide, without COST
    (seen,) = ops.get(f"/api/v1/projects/{world.project_id}").json()["budget"]
    assert seen["cost_minor"] is None


# L-12 ------------------------------------------------------------------------------------------------------------


def test_L_12_a_project_closes_only_when_its_work_is_complete(world: World) -> None:
    boss, worker = owner(world), member(world)
    project = internal_project(boss)
    pid = project["id"]
    assert send(boss, "POST", f"/api/v1/projects/{pid}/members",
                {"membership_id": str(world.member_membership_id)}).status_code == 200  # fmt: skip
    task = send(
        boss,
        "POST",
        "/api/v1/tasks",
        {"project_id": pid, "title": "Wireframes", "assignee_id": str(world.member_membership_id)},
    ).json()
    milestone = send(boss, "POST", f"/api/v1/projects/{pid}/milestones",
                     {"title": "Sign-off", "due_date": "2027-02-01"}).json()["milestones"][0]  # fmt: skip
    deliverable = send(worker, "POST", f"/api/v1/projects/{pid}/deliverables",
                       {"deliverable_type_id": str(world.deliverable_type_id), "title": "Wireframe deck",
                        "task_id": task["id"], "values": {"caption": "v1"}}).json()  # fmt: skip

    def close() -> Any:
        return send(boss, "POST", f"/api/v1/projects/{pid}/close", None, etag(boss.get(f"/api/v1/projects/{pid}")))

    refused = close()
    assert (refused.status_code, problem_code(refused)) == (409, "state.invalid_transition"), refused.content
    assert refused.json()["blocking"] == {"open_tasks": 1, "unapproved_deliverables": 1, "open_milestones": 1}

    # finish the work: deliverable reviewed, task through quality approval, milestone done
    submitted = send(worker, "POST", f"/api/v1/deliverables/{deliverable['id']}/submit",
                     {"link": "https://files.example.test/wireframes"}, deliverable["lock"])  # fmt: skip
    assert submitted.status_code == 200, submitted.content
    decided = send(boss, "POST", f"/api/v1/approvals/{review_request(boss, deliverable['id'])}/decide",
                   {"decision": "approve", "comment": "Clear and complete"})  # fmt: skip
    assert decided.status_code == 200, decided.content
    assert to_status(worker, task["id"], "in_progress").status_code == 200
    assert to_status(worker, task["id"], "in_review").status_code == 200
    assert send(lead(world), "POST", f"/api/v1/approvals/{quality_request(lead(world), task['id'])}/decide",
                {"decision": "approve", "comment": ""}).status_code == 200  # fmt: skip
    assert task_of(boss, task["id"]).json()["status"] == "done"
    assert close().json()["blocking"] == {"open_tasks": 0, "unapproved_deliverables": 0, "open_milestones": 1}
    assert (
        send(boss, "PATCH", f"/api/v1/projects/{pid}/milestones/{milestone['id']}", {"done": True}).status_code == 200
    )

    closed = close()
    assert closed.status_code == 200, closed.content
    assert closed.json()["status"] == "closed"
    late = send(boss, "POST", "/api/v1/tasks", {"project_id": pid, "title": "One more thing"})
    assert (late.status_code, problem_code(late)) == (409, "state.invalid_transition")
    edit = send(
        boss, "PATCH", f"/api/v1/projects/{pid}", {"name": "Renamed"}, etag(boss.get(f"/api/v1/projects/{pid}"))
    )
    assert problem_code(edit) == "state.invalid_transition"


# D-1, D-2, D-3 ---------------------------------------------------------------------------------------------------


def test_D_1_team_leads_assign_within_their_team_and_managers_within_their_project(world: World) -> None:
    team_lead, lead_id = person(world, "team_lead")
    outsider_id = add_member(world.organization_id, "team_member")[1]
    with as_owner(world) as actor:
        org_commands.appoint_leader(actor, world.team_unit_id, lead_id)
        tasks_before = Task.objects.count()

    ok = send(
        team_lead, "POST", "/api/v1/tasks", {"title": "Resize banners", "assignee_id": str(world.member_membership_id)}
    )
    assert ok.status_code == 201, ok.content
    assert ok.json()["status"] == "to_do"
    refused = send(team_lead, "POST", "/api/v1/tasks", {"title": "Not yours", "assignee_id": str(outsider_id)})
    assert (refused.status_code, problem_code(refused)) == (403, "policy.forbidden")
    assert refused.json()["rule"] == "D-1"
    with tenant_context(world.organization_id):
        assert Task.objects.count() == tasks_before + 1  # refused without side effects

    pm, pm_id = person(world, "project_manager")
    project = internal_project(pm)
    pid = project["id"]
    not_member = send(
        pm, "POST", "/api/v1/tasks", {"project_id": pid, "title": "Copy", "assignee_id": str(outsider_id)}
    )
    assert (not_member.status_code, problem_code(not_member)) == (403, "policy.forbidden")
    assert send(pm, "POST", f"/api/v1/projects/{pid}/members", {"membership_id": str(outsider_id)}).status_code == 200
    staffed = send(pm, "POST", "/api/v1/tasks", {"project_id": pid, "title": "Copy", "assignee_id": str(outsider_id)})
    assert staffed.status_code == 201, staffed.content  # across teams, because they are on the project
    assert pm_id != outsider_id


def test_D_2_a_task_with_deliverables_keeps_its_assignee(world: World) -> None:
    client = owner(world)
    task = task_of(client, world.task_id)
    assert task.json()["has_deliverables"] is True
    moved = send(client, "PATCH", f"/api/v1/tasks/{world.task_id}", {"assignee_id": str(world.owner_membership_id)},
                 etag(task))  # fmt: skip
    assert moved.status_code == 422
    assert {"field": "assignee_id", "code": "task_has_deliverables"} in moved.json()["errors"]


def test_D_3_planning_fields_change_only_by_a_supervisor(world: World) -> None:
    worker, boss = member(world), lead(world)
    task = task_of(worker, world.task_id)
    assert (task.json()["can_work"], task.json()["can_plan"]) == (True, False)
    replan = send(worker, "PATCH", f"/api/v1/tasks/{world.task_id}", {"due_date": "2027-05-01"}, etag(task))
    assert (replan.status_code, problem_code(replan)) == (403, "policy.forbidden")
    assert replan.json()["rule"] == "D-3"
    note = send(worker, "PATCH", f"/api/v1/tasks/{world.task_id}", {"description": "Using the spring palette"},
                etag(task))  # fmt: skip
    assert note.status_code == 200, note.content
    planned = send(boss, "PATCH", f"/api/v1/tasks/{world.task_id}", {"due_date": "2027-05-01", "priority": "high"},
                   etag(task_of(boss, world.task_id)))  # fmt: skip
    assert planned.status_code == 200, planned.content
    assert (planned.json()["due_date"], planned.json()["priority"]) == ("2027-05-01", "high")
    stale = send(boss, "PATCH", f"/api/v1/tasks/{world.task_id}", {"priority": "low"}, etag(task))
    assert (stale.status_code, problem_code(stale)) == (412, "conflict.version_mismatch")


# D-4, D-5 --------------------------------------------------------------------------------------------------------


def test_D_4_dependencies_stay_in_one_project_have_no_cycles_and_hold_back_review(world: World) -> None:
    boss, worker = owner(world), member(world)
    path = f"/api/v1/tasks/{world.task_id}/dependencies"
    added = send(boss, "POST", path, {"depends_on": str(world.second_task_id)})
    assert added.status_code == 200
    assert added.json()["depends_on"] == [str(world.second_task_id)]
    cycle = send(boss, "POST", f"/api/v1/tasks/{world.second_task_id}/dependencies", {"depends_on": str(world.task_id)})
    assert {"field": "depends_on", "code": "dependency_cycle"} in cycle.json()["errors"]
    other = send(boss, "POST", "/api/v1/tasks", {"project_id": internal_project(boss)["id"], "title": "Elsewhere"})
    across = send(boss, "POST", path, {"depends_on": other.json()["id"]})
    assert {"field": "depends_on", "code": "different_project"} in across.json()["errors"]
    by_worker = send(worker, "POST", f"/api/v1/tasks/{world.second_task_id}/dependencies",
                     {"depends_on": other.json()["id"]})  # fmt: skip
    assert by_worker.status_code == 403  # planning (delivery.tasks:assign) is not the worker's

    assert to_status(worker, world.task_id, "in_progress").status_code == 200
    waiting = to_status(worker, world.task_id, "in_review")
    assert {"field": "status", "code": "prerequisites_open"} in waiting.json()["errors"]
    send(boss, "DELETE", f"{path}/{world.second_task_id}")
    assert to_status(worker, world.task_id, "in_review").status_code == 200


def test_D_5_quality_approval_comes_from_someone_else_and_a_return_needs_a_comment(world: World) -> None:
    worker, boss = member(world), lead(world)
    assert to_status(worker, world.task_id, "in_progress").status_code == 200
    direct = to_status(worker, world.task_id, "done")
    assert direct.status_code == 422  # not a status one sets: only the approval finishes work
    assert to_status(worker, world.task_id, "in_review").status_code == 200

    request_id = quality_request(boss, world.task_id)
    mine = send(worker, "POST", f"/api/v1/approvals/{request_id}/decide", {"decision": "approve", "comment": ""})
    assert (mine.status_code, problem_code(mine)) == (403, "policy.sod_violation")
    silent = send(boss, "POST", f"/api/v1/approvals/{request_id}/decide", {"decision": "return", "comment": ""})
    assert {"field": "comment", "code": "comment_required"} in silent.json()["errors"]
    returned = send(boss, "POST", f"/api/v1/approvals/{request_id}/decide",
                    {"decision": "return", "comment": "Logo is cropped"})  # fmt: skip
    assert returned.status_code == 200, returned.content
    assert task_of(worker, world.task_id).json()["status"] == "in_progress"

    assert to_status(worker, world.task_id, "in_review").status_code == 200
    approved = send(boss, "POST", f"/api/v1/approvals/{quality_request(boss, world.task_id)}/decide",
                    {"decision": "approve", "comment": ""})  # fmt: skip
    assert approved.status_code == 200, approved.content
    done = task_of(worker, world.task_id).json()
    assert done["status"] == "done"
    assert done["completed_at"] is not None
    reopen = to_status(worker, world.task_id, "in_progress")
    assert (reopen.status_code, problem_code(reopen)) == (403, "policy.forbidden")  # a supervisor reopens


# D-6, D-7 --------------------------------------------------------------------------------------------------------


def test_D_7_a_version_is_submitted_only_with_the_required_fields(world: World) -> None:
    worker = member(world)
    path = f"/api/v1/deliverables/{world.deliverable_id}"
    current = worker.get(path)
    emptied = send(worker, "PATCH", path, {"values": {"caption": ""}}, etag(current))
    assert emptied.status_code == 200, emptied.content
    missing = send(worker, "POST", f"{path}/submit", {"link": "https://files.example.test/a"}, etag(emptied))
    assert missing.status_code == 422
    assert {"field": "values.caption", "code": "required"} in missing.json()["errors"]
    nothing = send(worker, "POST", f"{path}/submit", {}, etag(emptied))
    assert problem_code(nothing) == "validation.invalid"
    bad_type = send(owner(world), "POST", "/api/v1/deliverable-types",
                    {"name_en": "Odd", "fields": [{"key": "size", "kind": "choice", "choices": []}]})  # fmt: skip
    assert bad_type.status_code == 422


def test_D_6_review_is_by_someone_else_with_a_comment_and_changes_open_the_next_version(world: World) -> None:
    worker, boss = member(world), owner(world)
    path = f"/api/v1/deliverables/{world.deliverable_id}"
    assert to_status(worker, world.task_id, "in_progress").status_code == 200
    first = send(worker, "POST", f"{path}/submit", {"link": "https://files.example.test/v1", "note": "First cut"},
                 etag(worker.get(path)))  # fmt: skip
    assert first.status_code == 200, first.content
    assert first.json()["status"] == "in_review"
    assert to_status(worker, world.task_id, "in_review").status_code == 200  # the task waits for quality approval
    assert worker.get("/api/v1/approvals/inbox").json() == []  # never the contributor's to review
    request_id = review_request(boss, world.deliverable_id)
    own = send(worker, "POST", f"/api/v1/approvals/{request_id}/decide", {"decision": "approve", "comment": "ok"})
    assert problem_code(own) == "policy.sod_violation"
    silent = send(boss, "POST", f"/api/v1/approvals/{request_id}/decide", {"decision": "approve", "comment": ""})
    assert {"field": "comment", "code": "comment_required"} in silent.json()["errors"]

    changes = send(boss, "POST", f"/api/v1/approvals/{request_id}/decide",
                   {"decision": "return", "comment": "Brighter background"})  # fmt: skip
    assert changes.status_code == 200, changes.content
    after = worker.get(path).json()
    assert (after["status"], after["current_version"]) == ("changes_requested", 2)
    assert after["versions"][1]["decision"] == "changes_requested"
    assert after["versions"][1]["review_comment"] == "Brighter background"
    assert task_of(worker, world.task_id).json()["status"] == "in_progress"  # mirrored to the task
    pending = [r["subject_id"] for r in lead(world).get("/api/v1/approvals/inbox").json()]
    assert str(world.task_id) not in pending  # its quality approval was withdrawn

    second = send(worker, "POST", f"{path}/submit", {"link": "https://files.example.test/v2"}, etag(worker.get(path)))
    assert second.status_code == 200, second.content
    approved = send(boss, "POST", f"/api/v1/approvals/{review_request(boss, world.deliverable_id)}/decide",
                    {"decision": "approve", "comment": "Ready for the client"})  # fmt: skip
    assert approved.status_code == 200, approved.content
    final = worker.get(path).json()
    assert (final["status"], final["current_version"]) == ("approved", 2)
    assert final["versions"][0]["decision"] == "approved"
    assert final["versions"][0]["reviewer"]


def test_D_6_the_database_refuses_a_review_by_the_submitter(world: World) -> None:
    with tenant_context(world.organization_id):
        version = DeliverableVersion.objects.get(deliverable_id=world.deliverable_id, number=1)
        version.submitted_by_id = world.member_membership_id
        version.reviewer_id = world.member_membership_id
        version.decision = "approved"
        with pytest.raises(IntegrityError), transaction.atomic():
            version.save()


# D-9 -------------------------------------------------------------------------------------------------------------


def test_D_9_only_the_projects_manager_administers_it_and_risk_owners_are_members(world: World) -> None:
    pm, pm_id = person(world, "project_manager")
    project = f"/api/v1/projects/{world.project_id}"
    assert pm.get(project).status_code == 404  # not their project
    boss = owner(world)
    assert send(boss, "POST", f"{project}/members", {"membership_id": str(pm_id)}).status_code == 200
    assert pm.get(project).status_code == 200  # P: now on it
    refused = send(pm, "POST", f"{project}/risks", {"title": "Scope creep", "owner_id": str(pm_id)})
    assert (refused.status_code, problem_code(refused)) == (403, "policy.forbidden")
    worker = member(world)
    assert send(worker, "POST", f"{project}/milestones", {"title": "x", "due_date": "2027-01-01"}).status_code == 403

    outsider = add_member(world.organization_id, "team_member")[1]
    risk = send(boss, "POST", f"{project}/risks", {"title": "Scope creep", "owner_id": str(outsider)})
    assert {"field": "owner_id", "code": "owner_not_member"} in risk.json()["errors"]
    not_manager = send(boss, "PATCH", project, {"manager_id": str(world.member_membership_id)}, etag(boss.get(project)))
    assert {"field": "manager_id", "code": "invalid_member"} in not_manager.json()["errors"]
    handed = send(boss, "PATCH", project, {"manager_id": str(pm_id)}, etag(boss.get(project)))
    assert handed.status_code == 200, handed.content
    owned = send(pm, "POST", f"{project}/risks", {"title": "Scope creep", "owner_id": str(pm_id)})
    assert owned.status_code == 201, owned.content
    leaving = send(pm, "DELETE", f"{project}/members/{world.member_membership_id}")
    assert {"field": "membership_id", "code": "has_open_tasks"} in leaving.json()["errors"]


# D-10 ------------------------------------------------------------------------------------------------------------


def test_D_10_an_active_campaign_past_its_end_needs_an_extension_reason(world: World) -> None:
    boss = owner(world)
    yesterday = (clock.now().date() - timedelta(days=1)).isoformat()
    body = {"company_id": str(world.client_id), "name": "Back to school", "start_date": "2026-01-01",
            "end_date": yesterday, "status": "active"}  # fmt: skip
    refused = send(boss, "POST", "/api/v1/campaigns", body)
    assert {"field": "extension_reason", "code": "extension_reason_required"} in refused.json()["errors"]
    created = send(boss, "POST", "/api/v1/campaigns", {**body, "extension_reason": "Client extended the flight"})
    assert created.status_code == 201, created.content
    assert created.json()["overdue"] is True
    path = f"/api/v1/campaigns/{created.json()['id']}"
    cleared = send(boss, "PATCH", path, {"extension_reason": ""}, etag(created))
    assert {"field": "extension_reason", "code": "extension_reason_required"} in cleared.json()["errors"]
    ended = send(boss, "PATCH", path, {"status": "ended", "extension_reason": ""}, etag(created))
    assert ended.status_code == 200, ended.content


# P scope ---------------------------------------------------------------------------------------------------------


def test_P_scope_reaches_the_projects_clients_and_colleagues_one_works_with(world: World) -> None:
    pm, pm_id = person(world, "project_manager")
    stranger = add_member(world.organization_id, "team_member")[1]
    boss = owner(world)
    assert pm.get(f"/api/v1/companies/{world.client_id}").status_code == 404
    assert pm.get(f"/api/v1/people/{world.member_membership_id}").status_code == 404
    assert (
        send(boss, "POST", f"/api/v1/projects/{world.project_id}/members", {"membership_id": str(pm_id)}).status_code
        == 200
    )

    assert [p["id"] for p in pm.get("/api/v1/projects").json()] == [str(world.project_id)]
    assert pm.get(f"/api/v1/companies/{world.client_id}").status_code == 200  # the project's client
    assert pm.get(f"/api/v1/companies/{world.company_id}").status_code == 404  # another client
    assert pm.get(f"/api/v1/agreements/{world.agreement_id}").status_code == 200
    assert pm.get(f"/api/v1/people/{world.member_membership_id}").status_code == 200  # a colleague on the project
    assert pm.get(f"/api/v1/people/{stranger}").status_code == 404

    worker = member(world)  # R:P projects, O tasks
    assert [p["id"] for p in worker.get("/api/v1/projects").json()] == [str(world.project_id)]
    mine = {t["id"] for t in worker.get("/api/v1/tasks").json()}
    assert mine == {str(world.task_id)}  # only their own tasks, not the project's other work


def test_templates_and_deliverable_types_are_validated(world: World) -> None:
    boss = owner(world)
    nameless = send(boss, "POST", "/api/v1/project-templates", {"name_en": "Retainer", "phases": [{"tasks": []}]})
    assert {"field": "phases[0].name_en", "code": "name_required"} in nameless.json()["errors"]
    duplicate = send(
        boss,
        "POST",
        "/api/v1/deliverable-types",
        {"name_en": "Reel", "fields": [{"key": "a", "kind": "text"}, {"key": "a", "kind": "text"}]},
    )
    assert duplicate.status_code == 422
    worker = member(world)
    assert send(worker, "POST", "/api/v1/project-templates", {"name_en": "Mine"}).status_code == 403
    assert worker.get("/api/v1/deliverable-types").status_code == 200


def test_staffing_choices_follow_the_reach_of_the_one_staffing(world: World) -> None:
    everyone = {p["membership_id"]: p for p in owner(world).get("/api/v1/delivery/people").json()}
    assert str(world.member_membership_id) in everyone
    assert everyone[str(world.owner_membership_id)]["manages_projects"] is True
    assert everyone[str(world.member_membership_id)]["manages_projects"] is False
    team_lead, lead_id = person(world, "team_lead")
    with as_owner(world) as actor:
        org_commands.appoint_leader(actor, world.team_unit_id, lead_id)
    mine = {p["membership_id"] for p in team_lead.get("/api/v1/delivery/people").json()}
    assert mine == {str(lead_id), str(world.member_membership_id)}
    assert member(world).get("/api/v1/delivery/people").status_code == 403


def test_calendar_lists_deadlines_milestones_and_campaigns_within_reach(world: World) -> None:
    today = clock.now().date()
    boss = owner(world)
    due = today + timedelta(days=3)
    dates = {"start_date": today.isoformat(), "due_date": due.isoformat()}
    moved = send(boss, "PATCH", f"/api/v1/tasks/{world.task_id}", dates, etag(task_of(boss, world.task_id)))
    assert moved.status_code == 200, moved.content
    url = f"/api/v1/delivery/calendar?from={today - timedelta(days=5)}&to={today + timedelta(days=40)}"

    seen = {(i["kind"], i["id"]): i for i in boss.get(url).json()}
    assert seen["task", str(world.task_id)]["end"] == due.isoformat()
    assert seen["task", str(world.task_id)]["mine"] is False
    assert ("milestone", str(world.milestone_id)) in seen
    assert ("campaign", str(world.campaign_id)) in seen
    assert ("task", str(world.second_task_id)) not in seen  # no due date, no deadline

    mine = {(i["kind"], i["id"]): i for i in member(world).get(url + "&filter[mine]=true").json()}
    assert mine["task", str(world.task_id)]["mine"] is True
    assert ("milestone", str(world.milestone_id)) in mine  # a member of the project

    stranger, _ = person(world, "account_manager")  # C scope, but not this client's account manager
    assert stranger.get(url).json() == []

    backwards = boss.get(f"/api/v1/delivery/calendar?from={today}&to={today - timedelta(days=1)}")
    too_long = boss.get(f"/api/v1/delivery/calendar?from={today}&to={today + timedelta(days=101)}")
    assert problem_code(backwards) == problem_code(too_long) == "validation.invalid"
    assert too_long.json()["errors"] == [{"field": "to", "code": "range_too_long"}]
    assert boss.get("/api/v1/delivery/calendar").status_code == 200  # the current month by default
