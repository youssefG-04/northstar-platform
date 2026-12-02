"""S1.4: legal entities, tax codes and numbering (finance.settings) for existing organizations."""

from typing import Any

from django.db import migrations

from contexts.iam.template_sync import sync_new_capabilities


def sync(apps: Any, schema_editor: Any) -> None:
    sync_new_capabilities(apps, schema_editor, ("finance.settings:",))


class Migration(migrations.Migration):
    dependencies = [("iam", "0003_crm_settings_capability")]

    operations = [migrations.RunPython(sync, migrations.RunPython.noop)]
