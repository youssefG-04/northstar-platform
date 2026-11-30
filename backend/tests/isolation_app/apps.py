from django.apps import AppConfig


class IsolationAppConfig(AppConfig):
    """Test-only tenant module used to prove the kernel and the policy layer. Installed by settings.test only."""

    name = "tests.isolation_app"
    label = "isolation_app"

    def ready(self) -> None:
        from contexts.iam.catalogue import Capability, register_capability
        from northstar.api import api

        # Owner and Agency Admin manage everything; Team Member reads (no scope resolver -> sees nothing: fail closed
        # is demonstrated by scope O on widgets, resolved by owner_membership below); everyone else has no access.
        register_capability(
            Capability("isolation.widgets", "Isolation test widgets (test only)"),
            {"owner": "A", "agency_admin": "A", "team_member": "O"},
        )
        from .api import router

        api.add_router("/isolation/", router)
