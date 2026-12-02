from django.apps import AppConfig


class CrmConfig(AppConfig):
    name = "contexts.crm"
    label = "crm"
    verbose_name = "CRM"

    def ready(self) -> None:
        from contexts.org.application.commands import on_member_moved

        from . import policies  # noqa: F401 - registers the scope rules with the policy module
        from .application.companies import restamp_owner

        on_member_moved(restamp_owner)  # records follow their owner when a move says so (ADR-0029)
