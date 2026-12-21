"""Jobs that gave up (kernel/failures.py; ADR-0007 "retries and dead letters").

Celery acknowledges a task whose retries are spent, so the broker's dead-letter queue never sees it: the job is kept
in kernel_failedjob instead, as the owner role, and can be sent again. Also: every queue a task is routed to is read by
the workers that run locally and in the cell.
"""

import re
import uuid
from io import StringIO
from pathlib import Path
from typing import Any

import pytest
from celery import shared_task
from django.conf import settings
from django.core.management import call_command

from kernel.failures import organization_of
from kernel.models import FailedJob

pytestmark = pytest.mark.django_db(databases=["default", "owner"])
ROOT = Path(__file__).resolve().parents[2]
ATTEMPTS: list[str] = []


@shared_task(name="tests.always_fails", autoretry_for=(ValueError,), max_retries=2, default_retry_delay=0)
def always_fails(note: str, *, organization_id: str) -> None:
    ATTEMPTS.append(note)
    raise ValueError(f"cannot reach the provider for ali@example.com ({note})")


def test_a_job_that_spends_its_retries_is_kept_once_with_what_is_needed_to_send_it_again(monkeypatch: Any) -> None:
    ATTEMPTS.clear()
    organization = uuid.uuid4()
    kwargs = {"organization_id": str(organization)}
    # as a worker runs it, which reports an error instead of raising it (this setting wins over apply's throw=);
    # run inline, apply() follows each retry itself
    monkeypatch.setitem(always_fails.app.conf, "task_eager_propagates", False)
    assert always_fails.apply(args=["first"], kwargs=kwargs).state == "FAILURE"
    assert ATTEMPTS == ["first", "first", "first"]  # the first run and two retries
    job = FailedJob.objects.using("owner").get()  # one record: a retry is not a failure
    assert (job.task, job.args, job.kwargs) == ("tests.always_fails", ["first"], {"organization_id": str(organization)})
    assert job.organization_ref == organization
    assert job.error == "ValueError: cannot reach the provider for [redacted] (first)"  # no personal data
    assert (job.retried_at, job.dismissed_at) == (None, None)


def test_a_failed_job_can_be_sent_again_or_dismissed(monkeypatch: Any) -> None:
    sent: list[tuple[str, list[Any], dict[str, Any]]] = []
    monkeypatch.setattr(
        "kernel.management.commands.failed_jobs.current_app.send_task",
        lambda name, args, kwargs: sent.append((name, args, kwargs)),
    )
    first = FailedJob.objects.using("owner").create(
        task="einvoice.submit", args=["e-1"], kwargs={"organization_id": "o"}
    )
    second = FailedJob.objects.using("owner").create(task="notify.send_email", error="SMTPError: down")

    out = StringIO()
    call_command("failed_jobs", stdout=out)
    assert str(first.id) in out.getvalue()
    assert "SMTPError: down" in out.getvalue()

    call_command("failed_jobs", "--retry", str(first.id), stdout=StringIO())
    assert sent == [("einvoice.submit", ["e-1"], {"organization_id": "o"})]  # the same job, routed by its name
    call_command("failed_jobs", "--dismiss", str(second.id), stdout=StringIO())

    out = StringIO()
    call_command("failed_jobs", stdout=out)
    assert out.getvalue().strip() == "no failed jobs"  # neither is open any more
    out = StringIO()
    call_command("failed_jobs", "--all", stdout=out)
    assert "sent again" in out.getvalue()
    assert "dismissed" in out.getvalue()


def test_the_organization_comes_from_a_tenant_job_or_from_an_event() -> None:
    organization = uuid.uuid4()
    assert organization_of([], {"organization_id": str(organization)}) == organization
    assert organization_of([{"id": "e", "organization_id": str(organization)}], {}) == organization  # dispatch_event
    assert organization_of(["x"], {}) is None
    assert organization_of([], {"organization_id": "not-a-uuid"}) is None


def _queues(text: str) -> set[str]:
    return {q for found in re.findall(r"-Q ([\w,]+)", text) for q in found.split(",")}


def test_every_routed_queue_is_read_by_the_workers() -> None:
    routed = {route["queue"] for route in settings.CELERY_TASK_ROUTES.values()} | {settings.CELERY_TASK_DEFAULT_QUEUE}
    assert routed <= set(settings.NS_QUEUES), "a queue tasks are sent to is missing from NS_QUEUES"
    for local in ("Procfile.dev", "Makefile"):
        for line in (ROOT / local).read_text(encoding="utf-8").splitlines():
            if "celery -A northstar worker" in line:
                assert set(settings.NS_QUEUES) <= _queues(line), f"{local}: a worker does not read every queue"
    cell = (ROOT / "infra/tofu/modules/cell/variables.tf").read_text(encoding="utf-8")
    read = {q for found in re.findall(r'queues = "([\w,]+)"', cell) for q in found.split(",")}
    assert set(settings.NS_QUEUES) <= read, "the cell's workers do not read every queue"
    sqs = (ROOT / "infra/tofu/modules/cell/queues.tf").read_text(encoding="utf-8")
    assert set(settings.NS_QUEUES) <= set(re.findall(r'"(\w+)"', sqs.split("toset([", 1)[1].split("])", 1)[0]))
