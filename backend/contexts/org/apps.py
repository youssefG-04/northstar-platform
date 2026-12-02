from django.apps import AppConfig


class OrgConfig(AppConfig):
    """Organizational units (departments, groups, teams), memberships and leadership (ADR-0029)."""

    name = "contexts.org"
    label = "org"
    verbose_name = "Organization structure"
