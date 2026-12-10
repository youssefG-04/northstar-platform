from django.apps import AppConfig


class MigrationConfig(AppConfig):
    """Importing an organization from the legacy platform (FR-MIG-01, N-24; ADR-0051). It reads the migration
    toolkit's interchange output and loads it into a new organization through each context's legacy loader; no
    context depends on it."""

    name = "contexts.migration"
    label = "migration"
    verbose_name = "Legacy migration"
