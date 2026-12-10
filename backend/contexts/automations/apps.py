from django.apps import AppConfig


class AutomationsConfig(AppConfig):
    """Built-in automations (S1.11 part 4; FR-AUT-01): daily rules that notify the person who can act, never change a
    record, and speak once per subject and period. Each can be turned off in settings."""

    name = "contexts.automations"
    label = "automations"
    verbose_name = "Automations"

    def ready(self) -> None:
        from . import handlers, jobs  # noqa: F401 - the budget alert and the daily rules
