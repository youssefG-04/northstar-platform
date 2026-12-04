from django.apps import AppConfig


class ResourcingConfig(AppConfig):
    """Time entry, timesheets and their approval (S1.6a); bookings and the resource schedule (S1.6b)."""

    name = "contexts.resourcing"
    label = "resourcing"
    verbose_name = "Resourcing and time"

    def ready(self) -> None:
        from . import approvals_adapter, handlers, policies  # noqa: F401 - scope resolvers and event handlers

        approvals_adapter.register()
