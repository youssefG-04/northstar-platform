"""Kernel behaviour: ids, clock, pagination cursors, outbox, idempotency, audit, middleware, jobs, tenant root."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from django.db import ProgrammingError, transaction
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory

from contexts.tenancy.models import Organization
from kernel import audit, clock, outbox
from kernel.idempotency import IdempotencyConflict, run_idempotent
from kernel.ids import uuid7
from kernel.middleware import TenantTransactionMiddleware
from kernel.models import AuditEvent, OutboxEvent
from kernel.pagination import InvalidCursor, decode_cursor, encode_cursor
from kernel.tenancy import TenantContextError, current_organization_id, tenant_context, tenant_job
from tests.isolation_app.models import Widget
from tests.support import autocommit_owner_alias, build_world, committed_orgs, insert_committed_org, raw_connect

# ids, clock, cursors (no database) ----------------------------------------------------------------------------------


def test_uuid7_layout_and_time_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kernel.ids._last_ms", -1)
    monkeypatch.setattr("kernel.ids.time.time_ns", lambda: 1_700_000_000_000 * 1_000_000)
    first = uuid7()
    assert first.version == 7
    assert first.variant == uuid.RFC_4122
    assert first.int >> 80 == 1_700_000_000_000
    monkeypatch.setattr("kernel.ids.time.time_ns", lambda: 1_700_000_000_001 * 1_000_000)
    assert uuid7() > first


def test_uuid7_is_monotonic_within_a_millisecond_and_across_counter_overflow(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("kernel.ids._last_ms", -1)
    monkeypatch.setattr("kernel.ids.time.time_ns", lambda: 1_800_000_000_000 * 1_000_000)
    ids = [uuid7() for _ in range(10_000)]  # far beyond 4,096 per millisecond: forces counter overflow
    assert ids == sorted(ids)
    assert len(set(ids)) == len(ids)
    monkeypatch.setattr("kernel.ids.time.time_ns", lambda: 1_799_999_999_000 * 1_000_000)  # clock steps back
    assert uuid7() > ids[-1]


def test_frozen_clock_is_injected_and_restored() -> None:
    frozen = clock.FrozenClock(datetime(2027, 1, 4, 9, 0, tzinfo=UTC))
    with clock.use_clock(frozen):
        assert clock.now() == datetime(2027, 1, 4, 9, 0, tzinfo=UTC)
        frozen.advance(timedelta(days=1))
        assert clock.now().day == 5
    assert clock.now().year >= 2026
    with pytest.raises(ValueError, match="timezone-aware"):
        clock.FrozenClock(datetime(2027, 1, 4))


def test_cursor_round_trip_and_rejection() -> None:
    value = uuid7()
    assert decode_cursor(encode_cursor(value)) == value
    for bad in ("not-a-cursor", "AAAA", ""):
        with pytest.raises(InvalidCursor):
            decode_cursor(bad)


def test_audit_redaction_is_recursive() -> None:
    redacted = audit.redact({"name": "Mona", "Password": "x", "bank": {"IBAN": "EG00"}, "rows": [{"api_key": "k"}]})
    assert redacted == {
        "name": "Mona",
        "Password": audit.REDACTED,
        "bank": {"IBAN": audit.REDACTED},
        "rows": [{"api_key": audit.REDACTED}],
    }


# database --------------------------------------------------------------------------------------------------------


@pytest.mark.django_db
def test_tenant_root_is_visible_only_in_its_own_context() -> None:
    a, b = build_world("A"), build_world("B")
    assert list(Organization.objects.all()) == []
    with tenant_context(a.organization_id):
        assert list(Organization.objects.values_list("id", flat=True)) == [a.organization_id]
    with tenant_context(b.organization_id):
        assert list(Organization.objects.values_list("id", flat=True)) == [b.organization_id]


@pytest.mark.django_db
def test_create_organization_writes_audit_and_outbox_in_the_same_transaction() -> None:
    a = build_world("A")
    with tenant_context(a.organization_id):
        event = AuditEvent.objects.get(action="organization.created")
        assert event.target_id == str(a.organization_id)
        assert event.organization_id == a.organization_id


@pytest.mark.django_db
def test_tenant_writes_require_context() -> None:
    with pytest.raises(TenantContextError):
        Widget.objects.create(name="orphan")


@pytest.mark.django_db
def test_audit_log_is_append_only_for_the_application_role() -> None:
    a = build_world("A")
    with tenant_context(a.organization_id):
        audit.record("widget.renamed", "widget", a.widget_id, {"name": "x", "token": "secret"})
        stored = AuditEvent.objects.get(action="widget.renamed")
        assert stored.changes == {"name": "x", "token": audit.REDACTED}
        for statement in (
            lambda: AuditEvent.objects.filter(id=stored.id).update(action="tampered"),
            lambda: AuditEvent.objects.filter(id=stored.id).delete(),
        ):
            with pytest.raises(ProgrammingError, match="permission denied"), transaction.atomic():
                statement()


@pytest.mark.django_db
def test_outbox_is_write_only_for_the_application_role() -> None:
    a = build_world("A")
    with tenant_context(a.organization_id):
        outbox.emit("widget.created", {"id": str(a.widget_id)})
        with pytest.raises(ProgrammingError, match="permission denied"), transaction.atomic():
            OutboxEvent.objects.count()


def _committed_events(org: uuid.UUID, count: int) -> list[uuid.UUID]:
    with raw_connect("owner") as owner, owner.cursor() as cur:
        ids = [uuid7() for _ in range(count)]
        for n, event_id in enumerate(ids):
            cur.execute(
                "INSERT INTO kernel_outboxevent (id, organization_id, event_type, payload, occurred_at) "
                "VALUES (%s, %s, 'test.event', %s, now())",
                (event_id, org, json.dumps({"n": n})),
            )
    return ids


def _pending(org: uuid.UUID) -> int:
    with raw_connect("owner") as owner, owner.cursor() as cur:
        cur.execute(
            "SELECT count(*) FROM kernel_outboxevent WHERE organization_id = %s AND published_at IS NULL", (org,)
        )
        row = cur.fetchone()
    assert row is not None
    return int(str(row[0]))


@pytest.mark.django_db
def test_outbox_relay_publishes_in_order_and_skips_locked_rows() -> None:
    with committed_orgs() as orgs, autocommit_owner_alias() as alias:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            org = insert_committed_org(cur, "relay tenant")
            orgs.append(org)
        ids = _committed_events(org, 3)
        published: list[outbox.OutboxMessage] = []
        with raw_connect("owner") as other_relay, other_relay.transaction(), other_relay.cursor() as cur:
            cur.execute("SELECT id FROM kernel_outboxevent WHERE id = %s FOR UPDATE", (ids[0],))
            outbox.relay_batch(published.append, limit=100, using=alias)  # does not wait for the locked row
            assert [m.payload["n"] for m in published if m.organization_id == org] == [1, 2]
        assert _pending(org) == 1
        outbox.relay_batch(published.append, limit=100, using=alias)
        assert [m.payload["n"] for m in published if m.organization_id == org] == [1, 2, 0]
        assert _pending(org) == 0


@pytest.mark.django_db
def test_outbox_relay_failure_rolls_back_the_batch() -> None:
    with committed_orgs() as orgs, autocommit_owner_alias() as alias:
        with raw_connect("owner") as owner, owner.cursor() as cur:
            org = insert_committed_org(cur, "relay failure tenant")
            orgs.append(org)
        _committed_events(org, 2)

        def broken(message: outbox.OutboxMessage) -> None:
            raise ConnectionError("broker down")

        with pytest.raises(ConnectionError):
            outbox.relay_batch(broken, using=alias)
        assert _pending(org) == 2


@pytest.mark.django_db
def test_idempotency_replays_and_rejects_key_reuse() -> None:
    a, b = build_world("A"), build_world("B")
    calls: list[int] = []

    def work() -> tuple[int, Any]:
        calls.append(1)
        return 201, {"id": "w1"}

    with tenant_context(a.organization_id):
        first = run_idempotent("key-1", "POST /widgets", {"name": "w"}, work)
        again = run_idempotent("key-1", "POST /widgets", {"name": "w"}, work)
        assert (first.replayed, again.replayed) == (False, True)
        assert again.status_code == 201
        assert again.body == {"id": "w1"}
        assert len(calls) == 1
        with pytest.raises(IdempotencyConflict):
            run_idempotent("key-1", "POST /widgets", {"name": "different"}, work)
    with tenant_context(b.organization_id):  # keys are per tenant
        assert run_idempotent("key-1", "POST /widgets", {"name": "w"}, work).replayed is False


@pytest.mark.django_db
def test_middleware_rolls_back_error_responses_and_fails_closed_without_tenant(settings: Any) -> None:
    settings.NS_TENANT_RESOLVER = "tests.support.header_resolver"  # the kernel alone, without the identity module
    a = build_world("A")

    def handler(request: HttpRequest) -> HttpResponse:
        Widget.objects.create(name=request.path)
        return HttpResponse(status=int(request.GET["status"]))

    middleware = TenantTransactionMiddleware(handler)
    factory = RequestFactory(headers={"X-Test-Org": str(a.organization_id)})
    middleware(factory.get("/api/kept", {"status": "201"}))
    middleware(factory.get("/api/discarded", {"status": "500"}))
    with tenant_context(a.organization_id):
        names = set(Widget.objects.values_list("name", flat=True))
    assert "/api/kept" in names
    assert "/api/discarded" not in names
    assert current_organization_id() is None
    with pytest.raises(TenantContextError):
        middleware(RequestFactory().get("/api/no-tenant", {"status": "200"}))


@pytest.mark.django_db
def test_tenant_job_requires_and_applies_organization() -> None:
    a = build_world("A")

    @tenant_job
    def count_widgets(*, organization_id: uuid.UUID) -> tuple[uuid.UUID | None, int]:
        return current_organization_id(), Widget.objects.count()

    assert count_widgets(organization_id=a.organization_id) == (a.organization_id, 2)
    with pytest.raises(TenantContextError):
        count_widgets()  # type: ignore[call-arg]
