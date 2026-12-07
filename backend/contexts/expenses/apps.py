from django.apps import AppConfig


class ExpensesConfig(AppConfig):
    """What people spend for work, its receipts and approval (S1.7c)."""

    name = "contexts.expenses"
    label = "expenses"
    verbose_name = "Expenses"

    def ready(self) -> None:
        from . import approvals_adapter, policies  # noqa: F401 - scope resolvers

        approvals_adapter.register()
