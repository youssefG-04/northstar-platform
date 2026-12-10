"""S1.12 part 1: plans, seats, storage and features, enforced at the API (FR-TEN-03; API_SPECIFICATION §4).

Plans are set by hand by the operator in R1. A feature left out of the plan is refused with entitlement.not_in_plan
(never partial data); a limit refuses the one thing that would pass it."""

import uuid
from typing import Any

import pytest
from django.core.management import CommandError, call_command
from django.test import Client

from contexts.iam import directory
from contexts.iam.models import Membership
from contexts.subscription.application import entitlements
from contexts.subscription.domain import plans
from kernel.models import AuditEvent
from kernel.problems import Problem
from kernel.tenancy import tenant_context
from tests.support import World, build_world, sign_in_as
from tests.test_delivery import client_of, owner

pytestmark = pytest.mark.django_db
JSON = "application/json"


@pytest.fixture
def world() -> World:
    return build_world("Subscription")


def set_plan(world: World, **changes: Any) -> None:
    with tenant_context(world.organization_id):
        entitlements.set_plan(changes)


def code(response: Any) -> str:
    return str(response.json().get("code", ""))


def invite(client: Client, roles: list[str]) -> Any:
    body = {"email": f"new-{uuid.uuid4().hex[:8]}@example.test", "roles": roles}
    return client.post("/api/v1/invitations", body, content_type=JSON)


def test_the_pilot_plan_includes_everything_and_me_says_so(world: World) -> None:
    me = owner(world).get("/api/v1/me").json()
    assert me["features"] == ["ai", "portal"]
    shown = owner(world).get("/api/v1/subscription").json()
    assert (shown["plan"], shown["status"], shown["seats"]) == ("pilot", "active", 25)
    with tenant_context(world.organization_id):
        assert shown["seats_used"] == directory.seats_taken() > 0
    assert shown["storage_bytes"] == 50 * plans.GB
    assert shown["storage_used"] > 0  # the world's files
    assert client_of(world, world.member_membership_id).get("/api/v1/subscription").status_code == 403


def test_ai_left_out_of_the_plan_is_refused_at_every_ai_route_but_forgetting(world: World) -> None:
    set_plan(world, without=["ai"])
    client = owner(world)
    assert client.get("/api/v1/me").json()["features"] == ["portal"]
    for method, path in (("get", "/api/v1/ai/status"), ("get", "/api/v1/ai/settings"),
                         ("get", "/api/v1/ai/conversations")):  # fmt: skip
        response = getattr(client, method)(path)
        assert (response.status_code, code(response)) == (403, "entitlement.not_in_plan"), path
    asked = client.post("/api/v1/ai/conversations", {"question": "What is late?"}, content_type=JSON)
    assert code(asked) == "entitlement.not_in_plan"
    with tenant_context(world.organization_id):
        changed = AuditEvent.objects.get(action="subscription.changed")
        assert changed.changes == {"without": ["[]", "['ai']"]}


def test_the_portal_left_out_is_refused_to_clients_and_staff_but_access_can_still_be_removed(world: World) -> None:
    set_plan(world, without=["portal"])
    client, _ = sign_in_as(world, "client_user")
    home = client.get("/api/v1/portal/home")
    assert (home.status_code, code(home)) == (403, "entitlement.not_in_plan")
    staff = owner(world)
    assert code(staff.get("/api/v1/portal-brand")) == "entitlement.not_in_plan"
    users = f"/api/v1/companies/{world.client_id}/portal-users"
    assert code(staff.get(users)) == "entitlement.not_in_plan"
    removed = staff.delete(f"{users}/{world.portal_user_id}")
    assert removed.status_code == 200, removed.content

    set_plan(world, without=[])
    assert staff.get("/api/v1/portal-brand").status_code == 200


def test_seats_limit_invitations_and_reactivation_but_not_client_users(world: World) -> None:
    with tenant_context(world.organization_id):
        taken = directory.seats_taken()
    set_plan(world, seats=taken)
    client = owner(world)
    refused = invite(client, ["team_member"])
    assert (refused.status_code, code(refused)) == (403, "entitlement.limit_reached")
    assert refused.json()["errors"] == [{"field": "seats", "code": "entitlement.limit_reached"}]

    with tenant_context(world.organization_id):
        Membership.objects.filter(id=world.member_membership_id).update(status=Membership.Status.SUSPENDED)
        assert directory.seats_taken() == taken - 1  # a suspended member holds no seat
    set_plan(world, seats=taken - 1)
    back = client.post(f"/api/v1/memberships/{world.member_membership_id}/reactivate")
    assert code(back) == "entitlement.limit_reached"

    set_plan(world, seats=taken)
    assert client.post(f"/api/v1/memberships/{world.member_membership_id}/reactivate").status_code in (200, 204)
    set_plan(world, seats=None)
    assert invite(client, ["team_member"]).status_code == 201


def test_storage_limits_uploads(world: World) -> None:
    set_plan(world, storage_gb=0)
    body = {"name": "brief.pdf", "content_type": "application/pdf", "size": 1000}
    refused = owner(world).post("/api/v1/files/upload-intents", body, content_type=JSON)
    assert (refused.status_code, code(refused)) == (403, "entitlement.limit_reached")
    set_plan(world, storage_gb=None)
    assert owner(world).post("/api/v1/files/upload-intents", body, content_type=JSON).status_code == 201


def test_the_operator_sets_the_plan_by_hand_and_wrong_values_are_refused(world: World) -> None:
    org = str(world.organization_id)
    call_command("set_plan", org, "--status", "trial", "--seats", "40", "--without", "portal", "--ends-on",
                 "2027-03-31")  # fmt: skip
    with tenant_context(world.organization_id):
        view = entitlements.view()
    assert (view.status, view.seats, view.features, str(view.ends_on)) == ("trial", 40, ["ai"], "2027-03-31")
    call_command("set_plan", org, "--seats", "-1", "--without", "")
    with tenant_context(world.organization_id):
        assert (entitlements.view().seats, entitlements.view().features) == (25, ["ai", "portal"])
    with pytest.raises(CommandError):
        call_command("set_plan", org, "--without", "payroll")
    with tenant_context(world.organization_id), pytest.raises(Problem):
        entitlements.set_plan({"plan": "enterprise"})


def test_every_client_portal_route_needs_the_portal_feature() -> None:
    from contexts.iam.policy import POLICY_ATTR
    from northstar.api import api

    found = 0
    for _prefix, router in api._routers:
        for path_view in router.path_operations.values():
            for operation in path_view.operations:
                policy = getattr(operation.view_func, POLICY_ATTR, None)
                if policy is not None and policy.kind == "client":
                    found += 1
                    assert policy.feature == "portal", operation.view_func.__name__
    assert found > 0
