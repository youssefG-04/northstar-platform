from django.apps import AppConfig


class KernelConfig(AppConfig):
    """Cross-cutting kernel (tenancy context, policy, outbox, audit...). Named "kernel", not "platform",
    to avoid shadowing the standard-library module (BACKEND_ARCHITECTURE §1)."""

    name = "kernel"

    def ready(self) -> None:
        # the kernel's tasks, the outbox handler that sends waiting jobs, and the record of jobs that gave up, in every
        # process (a worker's pool may start fresh)
        from . import failures, jobs, tasks  # noqa: F401
