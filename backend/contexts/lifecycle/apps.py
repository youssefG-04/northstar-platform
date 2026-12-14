from django.apps import AppConfig


class LifecycleConfig(AppConfig):
    """The organization's lifecycle (S1.12): its export (FR-TEN-05, N-20). It reads every tenant table through the
    app registry and reaches files and people only through their public functions; no context depends on it."""

    name = "contexts.lifecycle"
    label = "lifecycle"
    verbose_name = "Lifecycle"

    def ready(self) -> None:
        from . import jobs, tasks  # noqa: F401 - deleting expired exports; building one (in every worker process)
