from django.apps import AppConfig


class PeopleConfig(AppConfig):
    """Employee profiles, positions, seniorities and skills, compensation and the working calendar (S1.1)."""

    name = "contexts.people"
    label = "people"
    verbose_name = "People"

    def ready(self) -> None:
        from . import policies  # noqa: F401 - registers scope resolvers and field classes
