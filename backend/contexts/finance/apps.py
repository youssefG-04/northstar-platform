from django.apps import AppConfig


class FinanceConfig(AppConfig):
    """Legal entities, tax codes and document numbering (minimal foundation, S1.4; invoices arrive in S1.7)."""

    name = "contexts.finance"
    label = "finance"
    verbose_name = "Finance"
