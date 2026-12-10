from django.apps import AppConfig


class SubscriptionConfig(AppConfig):
    """Plans, seats, storage and features (S1.12 part 1; FR-TEN-03), enforced at the API through kernel/entitlements."""

    name = "contexts.subscription"
    label = "subscription"
    verbose_name = "Subscription"

    def ready(self) -> None:
        from kernel import entitlements

        from .application.entitlements import Answers

        entitlements.register(Answers())
