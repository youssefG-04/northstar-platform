"""Daily jobs (S1.10): reminders, burn alerts, the nightly reconciliation of read models.

Contexts register a job with @daily("name"); it is called with the day, inside one tenant's context, so row-level
security applies as in a request. Celery beat runs `kernel.run_daily` once a day (CELERY_BEAT_SCHEDULE); it lists the
organizations as the owner role and queues one task per organization and job, so one tenant's failure never stops
another's, and each is retried on its own. Jobs must be idempotent: a day may run twice.
"""

from collections.abc import Callable
from datetime import date
from typing import Any

from celery import shared_task
from django.db import connections

from . import clock
from .jobs import tenant_task

DailyJob = Callable[[date], Any]
_JOBS: dict[str, DailyJob] = {}


def daily(name: str) -> Callable[[DailyJob], DailyJob]:
    def decorator(job: DailyJob) -> DailyJob:
        if name in _JOBS and _JOBS[name] is not job:
            raise ValueError(f"daily job {name!r} is registered twice")
        _JOBS[name] = job
        return job

    return decorator


def jobs() -> dict[str, DailyJob]:
    return dict(_JOBS)


def organizations(using: str = "owner") -> list[str]:
    with connections[using].cursor() as cursor:
        cursor.execute("SELECT id FROM tenancy_organization ORDER BY id")
        return [str(row[0]) for row in cursor.fetchall()]


@tenant_task("kernel.run_daily_job", autoretry_for=(Exception,), retry_backoff=True, max_retries=5)
def run_daily_job(name: str, day: str) -> Any:
    return _JOBS[name](date.fromisoformat(day))


@shared_task(name="kernel.run_daily")
def run_daily(day: str | None = None) -> int:
    """Queue every daily job for every organization; returns how many tasks were queued."""
    when = day or clock.now().date().isoformat()
    queued = 0
    for organization_id in organizations():
        for name in sorted(_JOBS):
            run_daily_job.delay(name, when, organization_id=organization_id)
            queued += 1
    return queued
