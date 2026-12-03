from django.apps import AppConfig


class CommercialConfig(AppConfig):
    """Service catalogue, rate cards, proposals, agreements and change orders (FR-COM, S1.4)."""

    name = "contexts.commercial"
    label = "commercial"
    verbose_name = "Commercial"

    def ready(self) -> None:
        from . import approvals_adapter, policies  # noqa: F401 - registers scope rules

        approvals_adapter.register()
