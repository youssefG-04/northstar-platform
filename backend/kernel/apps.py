from django.apps import AppConfig


class KernelConfig(AppConfig):
    """Cross-cutting kernel (tenancy context, policy, outbox, audit...). Named "kernel", not "platform",
    to avoid shadowing the standard-library module (BACKEND_ARCHITECTURE §1)."""

    name = "kernel"

    def ready(self) -> None:
        from . import tasks  # noqa: F401 - the kernel's tasks, in every process (a worker's pool may start fresh)
