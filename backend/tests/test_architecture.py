"""Architecture tests (G-PR-7): schema-level tenancy guarantees, role hardening and module boundaries."""

import subprocess
import sys
from pathlib import Path

import pytest
from django.apps import apps
from django.db import connections, models

from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

pytestmark = pytest.mark.django_db
BACKEND = Path(__file__).resolve().parents[1]
POLICY_FRAGMENT = "NULLIF(current_setting('app.org_id'::text, true), ''::text)"


def _rows(sql: str, params: list[str] | None = None) -> list[tuple[object, ...]]:
    with connections["default"].cursor() as cursor:
        cursor.execute(sql, params or [])
        return list(cursor.fetchall())


def _tenant_tables() -> list[str]:
    return [
        str(r[0])
        for r in _rows(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
            "JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'organization_id' AND NOT a.attisdropped "
            "WHERE n.nspname = 'public' AND c.relkind = 'r' ORDER BY 1"
        )
    ]


def test_every_tenant_model_inherits_tenant_model() -> None:
    offenders = [
        m._meta.label
        for m in apps.get_models()
        if any(f.name == "organization" for f in m._meta.concrete_fields) and not issubclass(m, TenantModel)
    ]
    assert offenders == []
    tables = set(_tenant_tables())
    assert {m._meta.db_table for m in apps.get_models() if issubclass(m, TenantModel)} == tables


def test_every_tenant_table_has_forced_rls_with_fail_closed_policy() -> None:
    tables = [*_tenant_tables(), "tenancy_organization"]
    assert len(tables) >= 6
    for table in tables:
        rls = _rows("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", [table])
        assert rls == [(True, True)], f"{table}: RLS not enabled and forced"
        policies = _rows("SELECT qual, with_check FROM pg_policies WHERE tablename = %s", [table])
        assert len(policies) == 1, f"{table}: expected exactly one policy, got {policies}"
        qual, check = policies[0]
        assert POLICY_FRAGMENT in str(qual), f"{table}: USING lacks NULLIF fail-closed guard"
        assert POLICY_FRAGMENT in str(check), f"{table}: WITH CHECK lacks NULLIF fail-closed guard"


def test_every_tenant_table_has_tenant_leading_unique_index() -> None:
    for table in _tenant_tables():
        index_defs = [str(r[0]) for r in _rows("SELECT indexdef FROM pg_indexes WHERE tablename = %s", [table])]
        assert any("UNIQUE" in d and "(organization_id, id)" in d for d in index_defs), (table, index_defs)


def test_relations_between_tenant_models_use_tenant_foreign_key() -> None:
    offenders = []
    for model in apps.get_models():
        if not issubclass(model, TenantModel):
            continue
        for field in model._meta.concrete_fields:
            target = getattr(field, "related_model", None)
            if (
                isinstance(field, models.ForeignKey)
                and isinstance(target, type)
                and issubclass(target, TenantModel)
                and not isinstance(field, TenantForeignKey)
            ):
                offenders.append(f"{model._meta.label}.{field.name}")
    assert offenders == []


def test_application_role_is_restricted() -> None:
    role = connections["default"].settings_dict["USER"]
    assert _rows(
        "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole FROM pg_roles WHERE rolname = %s", [role]
    ) == [(False, False, False, False)]
    owned = _rows("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tableowner = %s", [role])
    assert owned == [], f"application role owns tables: {owned}"


@pytest.mark.parametrize(
    ("table", "privilege", "granted"),
    [
        ("kernel_auditevent", "INSERT", True),
        ("kernel_auditevent", "SELECT", True),
        ("kernel_auditevent", "UPDATE", False),
        ("kernel_auditevent", "DELETE", False),
        ("kernel_outboxevent", "INSERT", True),
        ("kernel_outboxevent", "SELECT", False),
        ("kernel_outboxevent", "UPDATE", False),
        ("kernel_outboxevent", "DELETE", False),
        ("isolation_app_widget", "TRUNCATE", False),
    ],
)
def test_application_role_table_privileges(table: str, privilege: str, granted: bool) -> None:
    role = connections["default"].settings_dict["USER"]
    assert _rows("SELECT has_table_privilege(%s, %s, %s)", [role, table, privilege]) == [(granted,)]


def test_module_boundaries() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "importlinter.cli", "--no-cache"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
