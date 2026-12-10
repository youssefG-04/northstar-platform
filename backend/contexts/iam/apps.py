from django.apps import AppConfig


class IamConfig(AppConfig):
    name = "contexts.iam"
    label = "iam"
    verbose_name = "Identity and access"

    def ready(self) -> None:
        from . import jobs, signals  # noqa: F401 - allauth login handling; ending support access
