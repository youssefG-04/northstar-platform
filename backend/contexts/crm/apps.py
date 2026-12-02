from django.apps import AppConfig


class CrmConfig(AppConfig):
    name = "contexts.crm"
    label = "crm"
    verbose_name = "CRM"

    def ready(self) -> None:
        from . import policies  # noqa: F401 - registers the scope rules with the policy module
