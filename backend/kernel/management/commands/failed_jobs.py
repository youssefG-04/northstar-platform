"""Background jobs that gave up (kernel/failures.py): list them, send one again, or dismiss one.

    manage.py failed_jobs                 # those still open, newest first
    manage.py failed_jobs --all           # with the ones already sent again or dismissed
    manage.py failed_jobs --retry <id>    # send the job again, with the same arguments, to its own queue
    manage.py failed_jobs --dismiss <id>  # looked at, nothing to do

Sending a job again is safe: jobs are idempotent (ADR-0007), and an event's handlers that already ran skip it.
"""

import uuid
from typing import Any

from celery import current_app
from django.core.management.base import BaseCommand, CommandError

from kernel import clock
from kernel.models import FailedJob


def retry(job_id: uuid.UUID) -> FailedJob:
    job = FailedJob.objects.using("owner").filter(id=job_id).first()
    if job is None:
        raise CommandError(f"no failed job {job_id}")
    current_app.send_task(job.task, args=job.args, kwargs=job.kwargs)  # routed by name, as when it was first sent
    job.retried_at = clock.now()
    job.save(using="owner", update_fields=["retried_at"])
    return job


def dismiss(job_id: uuid.UUID) -> FailedJob:
    job = FailedJob.objects.using("owner").filter(id=job_id).first()
    if job is None:
        raise CommandError(f"no failed job {job_id}")
    job.dismissed_at = clock.now()
    job.save(using="owner", update_fields=["dismissed_at"])
    return job


class Command(BaseCommand):
    help = "List background jobs that gave up, send one again (--retry) or dismiss one (--dismiss)."

    def add_arguments(self, parser: Any) -> None:
        group = parser.add_mutually_exclusive_group()
        group.add_argument("--retry", type=uuid.UUID, metavar="ID", help="send this job again")
        group.add_argument("--dismiss", type=uuid.UUID, metavar="ID", help="mark this job as dealt with")
        group.add_argument("--all", action="store_true", help="include jobs already sent again or dismissed")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["retry"]:
            job = retry(options["retry"])
            self.stdout.write(f"sent again: {job.task} ({job.id})")
            return
        if options["dismiss"]:
            job = dismiss(options["dismiss"])
            self.stdout.write(f"dismissed: {job.task} ({job.id})")
            return
        rows = FailedJob.objects.using("owner").order_by("-failed_at")
        if not options["all"]:
            rows = rows.filter(retried_at=None, dismissed_at=None)
        jobs = list(rows[:200])
        if not jobs:
            self.stdout.write("no failed jobs")
            return
        for job in jobs:
            state = "sent again" if job.retried_at else "dismissed" if job.dismissed_at else "open"
            self.stdout.write(
                f"{job.id}  {job.failed_at:%Y-%m-%d %H:%M}  {state:<10}  {job.task}  "
                f"organization={job.organization_ref or '-'}\n    {job.error}"
            )
