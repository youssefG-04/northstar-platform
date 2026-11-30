from django.apps import AppConfig


class DevtoolsConfig(AppConfig):
    """Development-only tooling (installed by settings.dev only; never in deployable settings)."""

    name = "devtools"
    label = "devtools"
