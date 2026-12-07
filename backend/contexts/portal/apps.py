from django.apps import AppConfig


class PortalConfig(AppConfig):
    """The client portal (S1.9): who may use it for which client, its branding, and what clients see and decide."""

    name = "contexts.portal"
    label = "portal"
    verbose_name = "Client portal"

    def ready(self) -> None:
        from .application import brand, messages  # noqa: F401 - the logo's file context; event handlers
