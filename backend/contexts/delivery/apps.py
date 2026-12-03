from django.apps import AppConfig


class DeliveryConfig(AppConfig):
    """Projects, tasks, dependencies, deliverables and reviews, milestones, risks, campaigns (S1.5)."""

    name = "contexts.delivery"
    label = "delivery"
    verbose_name = "Delivery"

    def ready(self) -> None:
        from . import approvals_adapter, policies  # noqa: F401 - scope resolvers

        approvals_adapter.register()
