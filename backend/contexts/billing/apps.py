from django.apps import AppConfig


class BillingConfig(AppConfig):
    """Invoice runs and invoices (S1.7). The most downstream context: it reads agreements, time and projects."""

    name = "contexts.billing"
    label = "billing"
    verbose_name = "Billing"

    def ready(self) -> None:
        from . import approvals_adapter, policies, tasks  # noqa: F401 - scope resolvers and event handlers

        approvals_adapter.register()
