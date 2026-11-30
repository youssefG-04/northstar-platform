from django.apps import AppConfig


class IsolationAppConfig(AppConfig):
    """Test-only tenant module used to prove the kernel (S0.3). Installed by settings.test only."""

    name = "tests.isolation_app"
    label = "isolation_app"

    def ready(self) -> None:
        from northstar.api import api

        from .api import router

        api.add_router("/isolation/", router)
