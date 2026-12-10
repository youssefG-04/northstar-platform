"""S1.12 part 3: break-glass support access (FR-IAM-06; SOD-7, ST-OPS-01, N-23).

A Northstar operator holds no membership and reads nothing until an Owner approves an access, signed in within the
last minutes. The access lasts at most 72 hours, is read-only, never reaches sensitive classes, and every read that
returns data is in the organization's audit log, listed for the Owner. Revoking it, or its end, stops the next
request."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.core.management import CommandError, call_command
from django.test import Client

from contexts.iam import directory, support
from contexts.iam.models import Identity, Membership, SupportAccess
from contexts.notifications.models import Notification
from kernel import clock
from kernel.events import dispatch_event
from kernel.models import AuditEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world, make_identity, sign_in
from tests.test_delivery import client_of, owner

pytestmark = pytest.mark.django_db
JSON = "application/json"
REASON = "The invoice run of 1 December stops with an error."
TWENTY_MINUTES = 20 * 60


@pytest.fixture
def world() -> World:
    return build_world("Support")


def operator() -> Identity:
    identity = make_identity()
    call_command("support_operator", identity.email)
    identity.refresh_from_db()
    return identity


def ask(world: World, who: Identity, hours: int = 24) -> uuid.UUID:
    call_command("request_support_access", str(world.organization_id), who.email, "--reason", REASON,
                 "--hours", str(hours))  # fmt: skip
    with tenant_context(world.organization_id):
        return SupportAccess.objects.filter(operator=who).latest("requested_at").id


def into(world: World, who: Identity) -> tuple[Any, Client]:
    """The operator signs in and chooses the organization, as anyone does."""
    client = sign_in(Client(), who)
    body = {"organization_id": str(world.organization_id)}
    return client.post("/api/v1/session/organization", body, content_type=JSON), client


def approve(world: World, access_id: uuid.UUID) -> Any:
    return owner(world).post(f"/api/v1/support-access-requests/{access_id}/approve")


def test_SOD_7_a_request_tells_the_owners_and_opens_nothing(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    emitted: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr("contexts.iam.support.outbox.emit", lambda kind, payload: emitted.append((kind, payload)))
    who = operator()
    access_id = ask(world, who, hours=6)
    [(kind, payload)] = emitted
    assert kind == "iam.support_access_requested"
    assert set(payload["notify_membership_ids"]) == {str(world.owner_membership_id), str(world.co_owner_membership_id)}
    mail.outbox.clear()
    message = {"id": str(uuid.uuid4()), "organization_id": str(world.organization_id), "event_type": kind,
               "payload": payload, "occurred_at": "2026-12-10T09:00:00+00:00"}  # fmt: skip
    dispatch_event.apply(args=[message])
    with tenant_context(world.organization_id):
        told = Notification.objects.filter(kind=kind)
        assert {n.recipient_id for n in told} == {world.owner_membership_id, world.co_owner_membership_id}
    assert {m.subject for m in mail.outbox} == {"Approval needed: Northstar support access"}
    assert REASON in mail.outbox[0].body

    bound, _ = into(world, who)
    assert bound.status_code == 404  # no membership until an Owner approves
    listed = owner(world).get("/api/v1/support-access-requests").json()
    assert (listed[0]["id"], listed[0]["status"], listed[0]["hours"], listed[0]["reads"]) == (
        str(access_id), "requested", 6, 0,
    )  # fmt: skip


def test_SOD_7_only_operators_ask_with_a_reason_for_at_most_72_hours(world: World) -> None:
    who = operator()
    stranger = make_identity()
    with pytest.raises(CommandError, match=r"support\.not_an_operator"):
        call_command("request_support_access", str(world.organization_id), stranger.email, "--reason", REASON)
    with pytest.raises(CommandError, match=r"support\.too_long"):
        call_command("request_support_access", str(world.organization_id), who.email, "--reason", REASON,
                     "--hours", "73")  # fmt: skip
    with pytest.raises(CommandError, match=r"support\.reason_length"):
        call_command("request_support_access", str(world.organization_id), who.email, "--reason", "help")
    ask(world, who)
    with pytest.raises(CommandError, match="already has an open request"):
        ask(world, who)
    call_command("support_operator", who.email, "--remove")
    who.refresh_from_db()
    assert who.is_operator is False


def test_SOD_7_approval_needs_the_owner_signed_in_recently(world: World) -> None:
    access_id = ask(world, operator())
    url = f"/api/v1/support-access-requests/{access_id}/approve"
    member = client_of(world, world.member_membership_id)
    assert member.get("/api/v1/support-access-requests").status_code == 403
    assert member.post(url).status_code == 403
    stale = sign_in(Client(), world.owner, world.owner_membership_id, world.organization_id,
                    authenticated_ago=TWENTY_MINUTES)  # fmt: skip
    assert stale.post(url).json()["code"] == "auth.step_up_required"
    approved = approve(world, access_id)
    assert approved.status_code == 200, approved.content
    body = approved.json()
    assert body["status"] == "active"
    assert body["ends_at"] is not None
    assert approve(world, access_id).json()["code"] == "state.invalid_transition"


def test_SOD_7_support_reads_ordinary_records_never_writes_and_every_read_is_listed(world: World) -> None:
    who = operator()
    with tenant_context(world.organization_id):
        seats = directory.seats_taken()
    access_id = ask(world, who, hours=2)
    approve(world, access_id)
    bound, client = into(world, who)
    assert bound.status_code == 200, bound.content

    me = client.get("/api/v1/me").json()
    assert me["membership"]["type"] == "support"
    assert me["membership"]["roles"] == []
    assert me["support_ends_at"] is not None
    assert "people.compensation:read" not in me["capabilities"]
    companies = client.get("/api/v1/companies?limit=5")
    assert companies.status_code == 200
    assert str(world.company_id) in {c["id"] for c in companies.json()["items"]}
    secret = client.get(f"/api/v1/people/{world.member_membership_id}/compensation")
    assert secret.status_code == 403  # sensitive classes stay closed

    created = client.post("/api/v1/companies", {"name": {"en": "Support Co"}}, content_type=JSON)
    assert (created.status_code, created.json()["code"]) == (403, "policy.forbidden")
    with tenant_context(world.organization_id):
        assert directory.seats_taken() == seats  # support takes no seat
        paths = list(
            AuditEvent.objects.filter(action="support.read", target_id=str(access_id)).values_list(
                "changes__path", flat=True
            )
        )
        assert "/api/v1/companies?limit=5" in paths
        assert not any("compensation" in p for p in paths)  # a refused read returned nothing and is not listed
        assert all(e.actor_id == who.id for e in AuditEvent.objects.filter(action="support.read"))
    reads = owner(world).get(f"/api/v1/support-access-requests/{access_id}/reads").json()
    assert "/api/v1/companies?limit=5" in {r["path"] for r in reads}
    listed = owner(world).get("/api/v1/support-access-requests").json()[0]
    assert listed["reads"] == len(paths)


def test_SOD_7_revoking_stops_the_next_request(world: World) -> None:
    who = operator()
    access_id = ask(world, who)
    approve(world, access_id)
    _, client = into(world, who)
    assert client.get("/api/v1/companies").status_code == 200
    revoked = owner(world).post(f"/api/v1/support-access-requests/{access_id}/revoke")
    assert revoked.json()["status"] == "revoked"
    assert client.get("/api/v1/companies").json()["code"] == "auth.session_expired"
    bound, _ = into(world, who)
    assert bound.status_code == 404
    with tenant_context(world.organization_id):
        actions = set(AuditEvent.objects.filter(target_id=str(access_id)).values_list("action", flat=True))
    assert {"support_access.requested", "support_access.approved", "support_access.revoked"} <= actions


def test_SOD_7_access_ends_with_its_hours_and_a_new_one_can_be_approved(world: World) -> None:
    who = operator()
    first = ask(world, who, hours=1)
    approve(world, first)
    _, client = into(world, who)
    with tenant_context(world.organization_id):
        SupportAccess.objects.filter(id=first).update(ends_at=clock.now() - timedelta(seconds=1))
    assert client.get("/api/v1/companies").json()["code"] == "auth.session_expired"  # at once, before the job
    with tenant_context(world.organization_id):
        assert support.end_due(clock.now().date()) == 1
        ended = SupportAccess.objects.get(id=first)
        assert ended.status == "ended"
        assert ended.membership_id is not None
        membership = Membership.objects.get(id=ended.membership_id)
        assert membership.status == "left"

    second = ask(world, who)
    approve(world, second)
    with tenant_context(world.organization_id):
        again = Membership.objects.get(id=membership.id)
    assert (again.status, again.authz_version > membership.authz_version) == ("active", True)
    bound, client = into(world, who)
    assert bound.status_code == 200
    assert client.get("/api/v1/companies").status_code == 200


def test_a_request_can_be_declined(world: World) -> None:
    who = operator()
    access_id = ask(world, who)
    declined = owner(world).post(f"/api/v1/support-access-requests/{access_id}/revoke")
    assert declined.json()["status"] == "declined"
    assert approve(world, access_id).json()["code"] == "state.invalid_transition"
    assert owner(world).post(f"/api/v1/support-access-requests/{uuid.uuid4()}/revoke").status_code == 404
    bound, _ = into(world, who)
    assert bound.status_code == 404
