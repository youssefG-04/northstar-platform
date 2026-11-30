"""Grants for the application role (MULTI_TENANCY_DESIGN §3.1). Runs as the owner role, before any table exists,
so every table and sequence the owner creates afterwards is usable (DML only) by the application role."""

from typing import Any

from django.db import migrations

from kernel.migration_ops import app_role


def grant(apps: Any, schema_editor: Any) -> None:
    role = app_role()
    for statement in (
        "GRANT USAGE ON SCHEMA public TO " + role,
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO " + role,
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO " + role,
        "GRANT SELECT ON django_migrations TO " + role,
    ):
        schema_editor.execute(statement)


def revoke(apps: Any, schema_editor: Any) -> None:
    role = app_role()
    for statement in (
        "REVOKE SELECT ON django_migrations FROM " + role,  # noqa: S608 - DDL; role validated by ident()
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM " + role,  # noqa: S608 - DDL
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM " + role,
    ):
        schema_editor.execute(statement)


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    run_before = [("contenttypes", "0001_initial")]
    operations = [migrations.RunPython(grant, revoke)]
