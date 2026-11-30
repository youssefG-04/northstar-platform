"""Migration helpers for tenant tables (MULTI_TENANCY_DESIGN §3; spike rules R-1, R-3).

Identifiers are validated against a strict pattern before they are placed in DDL; values never are.
"""

import re
from typing import Any

from django.conf import settings
from django.db import migrations

_IDENT = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
TENANT_PREDICATE = "{column} = NULLIF(current_setting('app.org_id', true), '')::uuid"


def ident(name: str) -> str:
    if not _IDENT.match(name):
        raise ValueError(f"unsafe SQL identifier {name!r}")
    return name


def enable_tenant_rls(table: str, column: str = "organization_id") -> migrations.RunSQL:
    """ENABLE + FORCE row-level security with a fail-closed policy for USING and WITH CHECK (R-1)."""
    t, predicate = ident(table), TENANT_PREDICATE.format(column=ident(column))
    return migrations.RunSQL(
        sql=[
            f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY",
            f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY",
            f"CREATE POLICY tenant_isolation ON {t} USING ({predicate}) WITH CHECK ({predicate})",
        ],
        reverse_sql=[
            f"DROP POLICY IF EXISTS tenant_isolation ON {t}",
            f"ALTER TABLE {t} NO FORCE ROW LEVEL SECURITY",
            f"ALTER TABLE {t} DISABLE ROW LEVEL SECURITY",
        ],
    )


def composite_fk(table: str, column: str, ref_table: str) -> migrations.RunSQL:
    """(organization_id, column) REFERENCES ref_table (organization_id, id), plus its supporting index (R-3)."""
    t, c, r = ident(table), ident(column), ident(ref_table)
    name = ident(f"{t}_{c}_tfk"[:63])
    index = ident(f"{t}_{c}_tidx"[:63])
    return migrations.RunSQL(
        sql=[
            f"ALTER TABLE {t} ADD CONSTRAINT {name} FOREIGN KEY (organization_id, {c}) "
            f"REFERENCES {r} (organization_id, id)",
            f"CREATE INDEX {index} ON {t} (organization_id, {c})",
        ],
        reverse_sql=[f"DROP INDEX IF EXISTS {index}", f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS {name}"],
    )


def app_role() -> str:
    return ident(settings.NS_APP_DB_ROLE)


def restrict_app_privileges(table: str, revoke: list[str]) -> migrations.RunPython:
    """Remove privileges the default grants gave the application role (append-only and write-only tables)."""
    allowed = {"SELECT", "INSERT", "UPDATE", "DELETE"}
    if not revoke or not set(revoke) <= allowed:
        raise ValueError(f"revoke must be a subset of {sorted(allowed)}")
    t, privileges = ident(table), ", ".join(sorted(revoke))

    def forwards(apps: Any, schema_editor: Any) -> None:
        statement = "REVOKE " + privileges + " ON " + t + " FROM " + app_role()
        schema_editor.execute(statement)

    def backwards(apps: Any, schema_editor: Any) -> None:
        statement = "GRANT " + privileges + " ON " + t + " TO " + app_role()
        schema_editor.execute(statement)

    return migrations.RunPython(forwards, backwards)
