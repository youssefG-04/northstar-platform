"""S1.1: the organization-structure capability (departments, teams, members, leaders) for existing organizations."""

from typing import Any

from django.db import migrations

from contexts.iam.template_sync import sync_new_capabilities


def sync(apps: Any, schema_editor: Any) -> None:
    sync_new_capabilities(apps, schema_editor, ("people.structure:",))


class Migration(migrations.Migration):
    dependencies = [("iam", "0004_finance_settings_capability")]

    operations = [migrations.RunPython(sync, migrations.RunPython.noop)]
