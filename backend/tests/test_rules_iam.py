"""Identity-and-access rules SOD-1, SOD-2, SOD-3, SOD-9 and N-23 through the API (ST-AUTHZ-03; business_rules.yaml)."""

import uuid
from typing import Any

import pytest
from django.test import Client

from contexts.iam.models import Membership, MembershipClassGrant, MembershipRole
from kernel import outbox
from kernel.tenancy import tenant_context
from tests.support import PASSWORD, World, add_member, build_world, sign_in, sign_in_as

pytestmark = pytest.mark.django_db
TWENTY_MINUTES = 20 * 60


def post(client: Client, path: str, body: dict[str, Any] | None = None) -> Any:
    return client.post(path, body or {}, content_type="application/json")


def roles_of(world: World, membership_id: uuid.UUID) -> set[str]:
    with tenant_context(world.organization_id):
        return set(MembershipRole.objects.filter(membership_id=membership_id).values_list("template__key", flat=True))


def single_owner_world() -> World:
    """A world whose co-owner has been removed, so privileged grants apply immediately (one Owner)."""
    world = build_world("Solo")
    with tenant_context(world.organization_id):
        MembershipRole.objects.filter(membership_id=world.co_owner_membership_id).delete()
    return world


def assert_problem(response: Any, status: int, code: str, rule: str | None = None) -> None:
    body = response.json()
    assert (response.status_code, body["code"]) == (status, code), body
    if rule:
        assert body["rule"] == rule, body


# SOD-2 -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("privileged_role", ["owner", "agency_admin", "finance_manager", "hr_manager"])
def test_SOD_2_admin_cannot_grant_privileged_roles(privileged_role: str) -> None:
    world = build_world("A")
    admin, _ = sign_in_as(world, "agency_admin")
    response = post(admin, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": privileged_role})
    assert_problem(response, 403, "policy.sod_violation", "SOD-2")
    assert privileged_role not in roles_of(world, world.member_membership_id)


def test_SOD_2_hr_manager_cannot_grant_any_role() -> None:
    world = build_world("A")
    hr, _ = sign_in_as(world, "hr_manager")
    response = post(hr, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "agency_admin"})
    assert_problem(response, 403, "policy.forbidden")


def test_SOD_2_admin_can_grant_ordinary_roles() -> None:
    world = build_world("A")
    admin, _ = sign_in_as(world, "agency_admin")
    response = post(admin, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "sales_rep"})
    assert response.status_code == 200, response.content
    assert "sales_rep" in roles_of(world, world.member_membership_id)


def test_SOD_2_single_owner_grant_applies_and_notifies_all_owners(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(outbox, "emit", lambda event_type, payload: events.append((event_type, dict(payload))))
    world = single_owner_world()
    owner, _ = sign_in_as(world, "owner")
    response = post(owner, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "hr_manager"})
    assert response.status_code == 200, response.content
    assert response.json()["status"] == "granted"
    assert "hr_manager" in roles_of(world, world.member_membership_id)
    applied = [p for e, p in events if e == "iam.privileged_grant_applied"]
    assert applied
    assert applied[0]["notify_membership_ids"] == [str(world.owner_membership_id)]


def test_SOD_2_two_owners_require_a_second_owner_to_confirm(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(outbox, "emit", lambda event_type, payload: events.append((event_type, dict(payload))))
    world = build_world("A")
    _, target = add_member(world.organization_id, "team_member")
    owner, _ = sign_in_as(world, "owner")
    requested = post(owner, f"/api/v1/memberships/{target}/roles", {"role": "agency_admin"})
    assert requested.status_code == 202, requested.content
    request_id = requested.json()["request_id"]
    assert "agency_admin" not in roles_of(world, target)
    notified = next(p for e, p in events if e == "iam.privileged_grant_requested")
    assert set(notified["notify_membership_ids"]) == {str(world.owner_membership_id), str(world.co_owner_membership_id)}

    same_owner = post(owner, f"/api/v1/privileged-grants/{request_id}/confirm")
    assert_problem(same_owner, 403, "policy.sod_violation", "SOD-2")
    with tenant_context(world.organization_id):
        co_owner_identity = Membership.objects.get(id=world.co_owner_membership_id).identity
    co_owner = sign_in(Client(), co_owner_identity, world.co_owner_membership_id, world.organization_id)
    confirmed = post(co_owner, f"/api/v1/privileged-grants/{request_id}/confirm")
    assert confirmed.status_code == 204, confirmed.content
    assert "agency_admin" in roles_of(world, target)
    again = post(co_owner, f"/api/v1/privileged-grants/{request_id}/confirm")
    assert_problem(again, 409, "state.invalid_transition")


def test_SOD_2_invitations_cannot_carry_privileged_roles() -> None:
    world = build_world("A")
    owner, _ = sign_in_as(world, "owner")
    response = post(owner, "/api/v1/invitations", {"email": "x@example.test", "roles": ["finance_manager"]})
    assert_problem(response, 403, "policy.sod_violation", "SOD-2")


# SOD-3 -------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("data_class", ["COMP", "HLTH", "PERF"])
def test_SOD_3_admin_without_class_cannot_grant_it(data_class: str) -> None:
    world = build_world("A")
    admin, _ = sign_in_as(world, "agency_admin")
    response = post(admin, f"/api/v1/memberships/{world.member_membership_id}/classes", {"data_class": data_class})
    assert_problem(response, 403, "policy.sod_violation", "SOD-3")
    with tenant_context(world.organization_id):
        assert not MembershipClassGrant.objects.filter(membership_id=world.member_membership_id).exists()


def test_SOD_3_holder_can_grant_a_class_they_hold() -> None:
    world = build_world("A")
    owner, _ = sign_in_as(world, "owner")  # Owner holds COMP and COST by default
    response = post(owner, f"/api/v1/memberships/{world.member_membership_id}/classes", {"data_class": "COMP"})
    assert response.status_code == 204, response.content
    hr_only = post(owner, f"/api/v1/memberships/{world.member_membership_id}/classes", {"data_class": "HLTH"})
    assert_problem(hr_only, 403, "policy.sod_violation", "SOD-3")


def test_SOD_3_owner_grants_hr_manager_under_sod_2_although_lacking_its_classes() -> None:
    world = single_owner_world()
    owner, _ = sign_in_as(world, "owner")
    response = post(owner, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "hr_manager"})
    assert response.status_code == 200, response.content


def test_SOD_3_cannot_grant_a_template_carrying_classes_you_lack() -> None:
    world = build_world("A")
    admin, _ = sign_in_as(world, "agency_admin")  # finance_staff carries COST; the admin holds no class
    response = post(admin, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "finance_staff"})
    assert_problem(response, 403, "policy.sod_violation", "SOD-3")


# SOD-1 (self-grant; the full SOD-1 rule is R1, ST-AUTHZ-04) ---------------------------------------------------------


def test_self_grant_is_rejected() -> None:
    world = build_world("A")
    admin, admin_membership = sign_in_as(world, "agency_admin")
    response = post(admin, f"/api/v1/memberships/{admin_membership}/roles", {"role": "sales_rep"})
    assert_problem(response, 403, "policy.sod_violation", "SOD-1")


# SOD-9 -------------------------------------------------------------------------------------------------------------


def test_SOD_9_last_owner_cannot_leave_or_be_demoted() -> None:
    world = single_owner_world()
    owner, _ = sign_in_as(world, "owner")
    left = post(owner, "/api/v1/session/leave-organization")
    assert_problem(left, 403, "policy.sod_violation", "SOD-9")
    demoted = owner.delete(f"/api/v1/memberships/{world.owner_membership_id}/roles/owner")
    assert_problem(demoted, 403, "policy.sod_violation", "SOD-9")
    suspended = post(owner, f"/api/v1/memberships/{world.owner_membership_id}/suspend")
    assert_problem(suspended, 403, "policy.sod_violation", "SOD-1")
    assert "owner" in roles_of(world, world.owner_membership_id)


def test_SOD_9_one_of_two_owners_may_leave() -> None:
    world = build_world("A")
    owner, _ = sign_in_as(world, "owner")
    assert post(owner, "/api/v1/session/leave-organization").status_code == 204


def test_SOD_9_ownership_transfer_needs_reauthentication() -> None:
    world = single_owner_world()
    stale = sign_in(
        Client(), world.owner, world.owner_membership_id, world.organization_id, authenticated_ago=TWENTY_MINUTES
    )
    response = post(stale, "/api/v1/ownership/transfer", {"membership_id": str(world.member_membership_id)})
    assert_problem(response, 403, "auth.step_up_required")
    reauth = post(stale, "/_allauth/browser/v1/auth/reauthenticate", {"password": PASSWORD})
    assert reauth.status_code == 200, reauth.content
    response = post(stale, "/api/v1/ownership/transfer", {"membership_id": str(world.member_membership_id)})
    assert response.status_code == 204, response.content
    assert "owner" in roles_of(world, world.member_membership_id)
    assert "owner" not in roles_of(world, world.owner_membership_id)


# N-23 --------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/api/v1/memberships/{member}/roles", {"role": "finance_manager"}),
        ("/api/v1/memberships/{member}/classes", {"data_class": "COST"}),
        ("/api/v1/ownership/transfer", {"membership_id": "{member}"}),
        ("/api/v1/privileged-grants/{pending}/confirm", None),
    ],
)
def test_N_23_privileged_actions_require_recent_authentication(path: str, body: dict[str, str] | None) -> None:
    world = single_owner_world()
    member = str(world.member_membership_id)
    url = path.format(member=member, pending=world.pending_grant_id)
    payload = {k: v.format(member=member) for k, v in (body or {}).items()}
    stale = sign_in(
        Client(), world.owner, world.owner_membership_id, world.organization_id, authenticated_ago=TWENTY_MINUTES
    )
    response = post(stale, url, payload)
    assert_problem(response, 403, "auth.step_up_required")
    assert response.json()["reauthenticate_within_seconds"] == 300


def test_N_23_ordinary_actions_do_not_require_step_up() -> None:
    world = build_world("A")
    stale = sign_in(
        Client(), world.owner, world.owner_membership_id, world.organization_id, authenticated_ago=TWENTY_MINUTES
    )
    response = post(stale, f"/api/v1/memberships/{world.member_membership_id}/roles", {"role": "sales_rep"})
    assert response.status_code == 200, response.content
