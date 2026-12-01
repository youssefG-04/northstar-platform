from django.apps import AppConfig


class FilesConfig(AppConfig):
    name = "contexts.files"
    label = "files"
    verbose_name = "Files"

    def ready(self) -> None:
        from . import access, tasks  # noqa: F401 - registers the built-in contexts and the scan task
