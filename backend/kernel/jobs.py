"""Tenant-aware background tasks (ADR-0007; MULTI_TENANCY_DESIGN §4).

Every task payload carries organization_id; the task body runs inside tenant_context, so row-level security
applies to workers exactly as to requests. Tasks must be idempotent: delivery is at least once.

`send_after_commit` queues a task once the change that asks for it is saved. When the queue cannot take it (the
S1.13 part 4 game day stopped the queue: the change was saved, the request failed, and an export stayed queued for
good), the request still succeeds and the job is written to the outbox, whose relay retries until the queue is back
and then sends it (ADR-0056).
"""

import logging
import uuid
from collections.abc import Callable
from typing import Any

from celery import current_app, shared_task
from django.conf import settings
from django.db import transaction
from kombu.exceptions import OperationalError

from . import outbox
from .events import Event, subscribe
from .tenancy import TenantContextError, statement_timeout, tenant_context

log = logging.getLogger(__name__)
QUEUE_DOWN = (OperationalError, OSError)  # what sending raises when the broker cannot be reached
WAITING = "kernel.job_waiting"


def tenant_task(name: str, **options: Any) -> Callable[[Callable[..., Any]], Any]:
    """Register a Celery task that must be called with organization_id=... and runs in that tenant's context."""

    def decorator(func: Callable[..., Any]) -> Any:
        def run(*args: Any, organization_id: str | uuid.UUID | None = None, **kwargs: Any) -> Any:
            if organization_id is None:
                raise TenantContextError(f"task {name} requires organization_id")
            with tenant_context(organization_id):
                statement_timeout(settings.NS_JOB_STATEMENT_TIMEOUT_MS)
                return func(*args, **kwargs)

        run.__name__ = func.__name__
        run.__doc__ = func.__doc__
        return shared_task(name=name, **options)(run)  # queue: CELERY_TASK_ROUTES by name prefix

    return decorator


def send_after_commit(task: Any, *args: Any, organization_id: str | uuid.UUID, **kwargs: Any) -> None:
    """Queue a tenant task once the transaction commits; through the outbox when the queue is down."""
    organization = str(organization_id)

    def send() -> None:
        try:
            task.delay(*args, organization_id=organization, **kwargs)
        except QUEUE_DOWN:
            log.warning("job %s not queued, the queue is unavailable: kept in the outbox", task.name, exc_info=True)
            with tenant_context(organization):
                outbox.emit(WAITING, {"task": task.name, "args": list(args), "kwargs": kwargs})

    transaction.on_commit(send)


@subscribe(WAITING)
def send_waiting_job(event: Event) -> None:
    """The relay got the event through, so the queue is back: send the job it kept."""
    payload = event.payload
    current_app.send_task(
        payload["task"],
        args=payload["args"],
        kwargs={**payload["kwargs"], "organization_id": str(event.organization_id)},
    )
