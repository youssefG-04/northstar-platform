from django.apps import AppConfig


class AnalyticsConfig(AppConfig):
    """Read models, profitability, burn, utilization and the role dashboards (S1.10, FR-ANA-01..05)."""

    name = "contexts.analytics"
    label = "analytics"
    verbose_name = "Analytics"

    def ready(self) -> None:
        from . import handlers, jobs, policies  # noqa: F401 - event consumers, the nightly job, scope rules
