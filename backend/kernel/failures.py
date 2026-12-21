"""Jobs that gave up (ADR-0007, "retries and dead letters").

A task with `autoretry_for` is sent again as a new message on each retry, and once its retries are spent Celery
acknowledges the failed message. The broker's dead-letter queue therefore only ever sees jobs whose worker crashed,
never jobs that failed, and a job that failed for good would leave no trace: an e-mail never sent, an event never
handled, an e-invoice never registered.

Every such job is kept instead, in kernel_failedjob (written as the owner role: the table holds every organization's
jobs), and logged at ERROR as "job gave up", which the cell's alarm counts. `manage.py failed_jobs` lists them, sends
one again or dismisses it.
"""

import logging
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from celery.signals import task_failure

from .logs import scrub

log = logging.getLogger("northstar.jobs")
GAVE_UP = "job gave up"  # the alarm's log pattern (infra/tofu/modules/cell/alarms.tf): keep it unchanged
MAX_ERROR = 2000


def organization_of(args: Sequence[Any], kwargs: Mapping[str, Any]) -> uuid.UUID | None:
    """A tenant task carries organization_id=...; a domain event carries it in its message."""
    value = kwargs.get("organization_id")
    if value is None and args and isinstance(args[0], Mapping):
        value = args[0].get("organization_id")
    try:
        return uuid.UUID(str(value)) if value is not None else None
    except ValueError:
        return None


def describe(exception: BaseException) -> str:
    return scrub(f"{type(exception).__name__}: {exception}")[:MAX_ERROR]


def record(
    task: str, task_id: str, args: Sequence[Any], kwargs: Mapping[str, Any], exception: BaseException
) -> uuid.UUID | None:
    """Keep the job and log it. Never raises: a failure to record must not hide the job's own failure."""
    from .models import FailedJob

    organization = organization_of(args, kwargs)
    log.error("%s: task=%s id=%s organization=%s", GAVE_UP, task, task_id, organization)
    try:
        row = FailedJob.objects.using("owner").create(
            task=task[:200],
            task_id=(task_id or "")[:64],
            args=list(args),
            kwargs=dict(kwargs),
            organization_ref=organization,
            error=describe(exception),
        )
    except Exception:
        log.exception("%s, and it could not be kept: task=%s id=%s", GAVE_UP, task, task_id)
        return None
    return row.id


@task_failure.connect
def on_task_failure(
    sender: Any = None,
    task_id: str | None = None,
    exception: BaseException | None = None,
    args: Sequence[Any] | None = None,
    kwargs: Mapping[str, Any] | None = None,
    **_: Any,
) -> None:
    """Sent once a task raised and has no retries left (a retry raises celery's Retry, which is not a failure)."""
    name = getattr(sender, "name", None) or str(sender)
    record(name, task_id or "", list(args or ()), dict(kwargs or {}), exception or RuntimeError("unknown"))
