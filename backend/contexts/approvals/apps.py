from django.apps import AppConfig


class ApprovalsConfig(AppConfig):
    """One approval engine for every context (S1.2): chains, requests, steps, inbox."""

    name = "contexts.approvals"
    label = "approvals"
    verbose_name = "Approvals"

    def ready(self) -> None:
        from . import jobs  # noqa: F401 - registers the daily reminder
