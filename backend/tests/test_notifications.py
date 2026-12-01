"""Outbox consumers, notifications and e-mail (ADR-0007; BACKEND_ARCHITECTURE §9; SOD-2 Owner alerts)."""

import re
import uuid
from typing import Any

import pytest
from django.core import mail
from django.test import Client

from contexts.iam.models import Membership
from contexts.notifications.models import Notification
from kernel.events import dispatch_event, handlers_for
from kernel.models import ProcessedEvent
from kernel.tenancy import tenant_context
from tests.support import World, build_world, sign_in, sign_in_as

pytestmark = pytest.mark.django_db


def event(world: World, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
    """The message the outbox relay publishes (kernel/management/commands/run_outbox_relay.py)."""
    return {
        "id": str(uuid.uuid4()),
        "organization_id": str(world.organization_id),
        "event_type": event_type,
        "payload": payload,
        "occurred_at": "2027-01-04T09:00:00+00:00",
    }


def owners(world: World) -> list[str]:
    return [str(world.owner_membership_id), str(world.co_owner_membership_id)]


def test_SOD_2_privileged_grant_request_notifies_every_owner_in_app_and_by_email_in_their_language() -> None:
    world = build_world("A")
    with tenant_context(world.organization_id):
        co_owner = Membership.objects.select_related("identity").get(id=world.co_owner_membership_id).identity
    co_owner.locale = "ar"
    co_owner.save(update_fields=["locale"])
    mail.outbox.clear()
    dispatch_event.apply(
        args=[
            event(
                world,
                "iam.privileged_grant_requested",
                {"role": "hr_manager", "request_id": "r", "notify_membership_ids": owners(world)},
            )
        ]
    )
    with tenant_context(world.organization_id):
        notes = Notification.objects.filter(kind="iam.privileged_grant_requested", params__role="hr_manager")
        assert {str(n.recipient_id) for n in notes} == set(owners(world))
        assert notes.first().params["role_name_ar"] == "مدير الموارد البشرية"  # type: ignore[union-attr]
    subjects = {m.to[0]: m.subject for m in mail.outbox}
    assert subjects[world.owner.email] == "Approval needed: privileged role"
    assert subjects[co_owner.email] == "مطلوب تأكيد: دور بصلاحيات عالية"
    arabic = next(m for m in mail.outbox if m.to[0] == co_owner.email)
    html = arabic.alternatives[0][0]  # type: ignore[attr-defined]
    assert 'dir="rtl"' in html
    assert "مدير الموارد البشرية" in arabic.body


def test_redelivered_events_take_effect_once_per_handler() -> None:
    world = build_world("A")
    message = event(
        world, "iam.ownership_transferred", {"to_membership_id": "x", "notify_membership_ids": owners(world)}
    )
    first = dispatch_event.apply(args=[message]).get()
    second = dispatch_event.apply(args=[message]).get()  # at-least-once delivery: the same event again
    assert first
    assert second == []
    with tenant_context(world.organization_id):
        assert Notification.objects.filter(kind="iam.ownership_transferred").count() == 2  # one per Owner, not four
        assert ProcessedEvent.objects.filter(event_id=message["id"]).count() == len(
            handlers_for("iam.ownership_transferred")
        )


def test_file_scan_outcomes_notify_the_uploader_only_when_a_file_did_not_pass() -> None:
    world = build_world("A")
    base = {"file_id": str(uuid.uuid4()), "uploaded_by": str(world.owner_membership_id), "name": "brief.pdf"}
    dispatch_event.apply(args=[event(world, "files.file_scanned", {**base, "status": "available", "reason": ""})])
    dispatch_event.apply(
        args=[event(world, "files.file_scanned", {**base, "status": "quarantined", "reason": "files.malware"})]
    )
    with tenant_context(world.organization_id):
        kinds = list(Notification.objects.filter(recipient_id=world.owner_membership_id).values_list("kind", flat=True))
    assert "files.quarantined" in kinds
    assert "files.available" not in kinds


def test_notifications_api_lists_only_my_own_and_marks_read() -> None:
    world = build_world("A")
    dispatch_event.apply(
        args=[
            event(
                world, "iam.privileged_grant_applied", {"role": "agency_admin", "notify_membership_ids": owners(world)}
            )
        ]
    )
    owner, _ = sign_in_as(world, "owner")
    page = owner.get("/api/v1/notifications").json()
    assert page["unread"] == 2  # the world's seeded one and the grant
    assert {n["kind"] for n in page["items"]} == {"iam.privileged_grant_requested", "iam.privileged_grant_applied"}
    assert owner.post("/api/v1/notifications/read", {"all": True}, content_type="application/json").status_code == 204
    assert owner.get("/api/v1/notifications?unread_only=true").json() == {"items": [], "next_cursor": None, "unread": 0}
    with tenant_context(world.organization_id):
        co_owner = Membership.objects.get(id=world.co_owner_membership_id).identity
    other = sign_in(Client(), co_owner, world.co_owner_membership_id, world.organization_id)
    mine = other.get("/api/v1/notifications").json()["items"]
    assert [n["kind"] for n in mine] == ["iam.privileged_grant_applied"]  # never the owner's other notification


def test_relay_publishes_the_outbox_message_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime

    from kernel.management.commands import run_outbox_relay
    from kernel.outbox import OutboxMessage

    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(dispatch_event, "delay", lambda message: sent.append(message))
    run_outbox_relay.enqueue(
        OutboxMessage(uuid.uuid4(), uuid.uuid4(), "x.y", {"a": 1}, datetime(2027, 1, 4, tzinfo=UTC))
    )
    assert set(sent[0]) == {"id", "organization_id", "event_type", "payload", "occurred_at"}


def test_ST_AUTHN_03_reset_email_is_sent_by_the_worker_in_the_requesters_language(settings: Any) -> None:
    from tests.support import make_identity

    settings.EMAIL_BACKEND = "kernel.mail.QueuedEmailBackend"  # pytest-django swaps in locmem; use the real path
    identity = make_identity(mfa=False)
    mail.outbox.clear()
    response = Client().post(
        "/_allauth/browser/v1/auth/password/request",
        {"email": identity.email},
        content_type="application/json",
        headers={"Accept-Language": "ar"},
    )
    assert response.status_code == 200
    assert len(mail.outbox) == 1  # delivered by the notify.send_email task (inline in tests)
    assert re.search(r"[\u0600-\u06FF]", str(mail.outbox[0].subject))  # Arabic subject (allauth's ar locale)
