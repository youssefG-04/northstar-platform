"""S1.3: the sales settings capability (pipelines, stages, sources, custom fields) for existing organizations."""

from typing import Any

from django.db import migrations

from contexts.iam.template_sync import sync_new_capabilities


def sync(apps: Any, schema_editor: Any) -> None:
    sync_new_capabilities(apps, schema_editor, ("crm.settings:",))


class Migration(migrations.Migration):
    dependencies = [("iam", "0002_sales_hierarchy_roles")]

    operations = [migrations.RunPython(sync, migrations.RunPython.noop)]
