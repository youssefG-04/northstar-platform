from django.apps import AppConfig


class KernelConfig(AppConfig):
    """Cross-cutting kernel (tenancy context, policy, outbox, audit...). Named "kernel", not "platform",
    to avoid shadowing the standard-library module (BACKEND_ARCHITECTURE §1)."""

    name = "kernel"
