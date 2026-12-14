"""The job queue down (S1.13 part 4 game day; ADR-0056): a change that asks for a job is saved and answered as usual,
and the job waits in the outbox until the relay can send it. E-mail is sent at once instead."""

import types
import uuid
from typing import Any

import httpx
import pytest
from django.core import mail
from kombu.exceptions import OperationalError

from contexts.files.tasks import scan_file
from contexts.lifecycle.models import Export
from contexts.lifecycle.tasks import build_export
from kernel import jobs, outbox
from kernel.events import Event
from kernel.mail import send_email
from kernel.tenancy import tenant_context
from tests.support import build_world, sign_in_as
from tests.test_delivery import owner
from tests.test_files import PDF, intent

pytestmark = pytest.mark.django_db


def _down(*args: Any, **kwargs: Any) -> None:
    raise OperationalError('Could not connect to the endpoint URL: "http://127.0.0.1:9324/"')


@pytest.fixture
def kept(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    """What is written to the outbox (the app role may only write it; the relay reads it as the owner)."""
    written: list[tuple[str, dict[str, Any]]] = []
    emit = outbox.emit

    def spy(event_type: str, payload: dict[str, Any]) -> uuid.UUID:
        if event_type == jobs.WAITING:
            written.append((event_type, dict(payload)))
        return emit(event_type, payload)

    monkeypatch.setattr(outbox, "emit", spy)  # kernel.jobs calls outbox.emit through the module
    return written


def test_an_export_asked_while_the_queue_is_down_is_sent_when_it_is_back(
    monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Any, kept: list[Any]
) -> None:
    world = build_world("Queue down")
    monkeypatch.setattr(build_export, "delay", _down)
    with django_capture_on_commit_callbacks(execute=True):
        asked = owner(world).post("/api/v1/organization/export")
    assert asked.status_code == 202
    export_id = asked.json()["id"]
    with tenant_context(world.organization_id):
        assert Export.objects.get(id=export_id).status == "queued"
    assert kept == [(jobs.WAITING, {"task": "lifecycle.export", "args": [export_id], "kwargs": {}})]

    sent: list[tuple[str, list[Any], dict[str, Any]]] = []
    monkeypatch.setattr(
        jobs, "current_app", types.SimpleNamespace(send_task=lambda n, args, kwargs: sent.append((n, args, kwargs)))
    )
    payload = kept[0][1]
    jobs.send_waiting_job(Event(uuid.uuid4(), world.organization_id, jobs.WAITING, payload, ""))
    assert sent == [("lifecycle.export", [export_id], {"organization_id": str(world.organization_id)})]


def test_an_upload_completed_while_the_queue_is_down_is_scanned_later(
    monkeypatch: pytest.MonkeyPatch, django_capture_on_commit_callbacks: Any, kept: list[Any]
) -> None:
    world = build_world("Queue down files")
    client, _ = sign_in_as(world, "owner")
    created = intent(client, "brief.pdf", "application/pdf", len(PDF)).json()
    target = created["upload"]
    httpx.post(target["url"], data=target["fields"], files={"file": ("brief.pdf", PDF, "application/pdf")}, timeout=15)
    monkeypatch.setattr(scan_file, "delay", _down)
    with django_capture_on_commit_callbacks(execute=True):
        done = client.post(f"/api/v1/files/{created['file_id']}/complete")
    assert (done.status_code, done.json()["status"]) == (202, "scanning")
    assert kept == [(jobs.WAITING, {"task": "files.scan", "args": [created["file_id"]], "kwargs": {}})]


def test_e_mail_is_sent_at_once_while_the_queue_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(send_email, "delay", _down)
    sent = mail.EmailMessage("Hello", "Body", to=["someone@example.com"]).send()
    assert sent == 1
    assert [m.subject for m in mail.outbox] == ["Hello"]
