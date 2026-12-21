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
        ("kernel_failedjob", "SELECT", False),  # every organization's jobs, with their arguments: owner role only
        ("kernel_failedjob", "INSERT", False),
        ("kernel_failedjob", "UPDATE", False),
        ("kernel_failedjob", "DELETE", False),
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


# Global (non-tenant) tables, each reviewed (MULTI_TENANCY_DESIGN §3.2). Adding one requires a review and this list.
GLOBAL_TABLES = {
    "django_migrations": "platform: migration history",
    "django_content_type": "framework metadata",
    "auth_permission": "framework metadata (unused: authorization is the policy module)",
    "auth_group": "framework (unused)",
    "auth_group_permissions": "framework (unused)",
    "django_session": "server-side sessions, keyed by an unguessable id",
    "iam_identity": "global login (an identity may belong to several organizations)",
    "account_emailaddress": "allauth: identity e-mail addresses",
    "account_emailconfirmation": "allauth: e-mail confirmation keys",
    "usersessions_usersession": "allauth: an identity's sessions, for listing and revocation",
    "tenancy_organization": "the tenant root itself; RLS on id (tested above)",
    "kernel_failedjob": "jobs that gave up, of every organization; owner role only, no application-role access",
}


def test_every_table_is_tenant_owned_or_reviewed_global() -> None:
    tables = {str(r[0]) for r in _rows("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}
    unreviewed = sorted(tables - set(_tenant_tables()) - set(GLOBAL_TABLES))
    assert unreviewed == [], f"tables with neither organization_id nor a reviewed global entry: {unreviewed}"
    assert set(GLOBAL_TABLES) <= tables, f"stale entries: {sorted(set(GLOBAL_TABLES) - tables)}"


def test_security_definer_functions_are_reviewed_and_hardened() -> None:
    functions = _rows(
        "SELECT p.proname, p.proconfig, has_function_privilege('public', p.oid, 'EXECUTE') "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND p.prosecdef"
    )
    assert [f[0] for f in functions] == ["iam_identity_memberships"]
    name, config, public_execute = functions[0]
    settings_list = [str(c) for c in config] if isinstance(config, list) else []
    assert any(c.startswith("search_path=") for c in settings_list), f"{name}: search_path not pinned"
    assert public_execute is False, f"{name}: executable by PUBLIC"


def test_default_connection_runs_as_the_application_role() -> None:
    """Guards the test setup itself: with connection pooling, a stale pool could keep owner (BYPASSRLS) connections."""
    assert _rows("SELECT current_user") == [("ns_app",)]


def test_api_schema_names_are_unique() -> None:
    """OpenAPI components are keyed by class name: two schemas with one name silently overwrite each other in the
    generated contract and client (found in the sales-hierarchy work: two MemberOut classes)."""
    import importlib
    import pkgutil

    from ninja import Schema

    import contexts

    seen: dict[str, str] = {}
    duplicates = []
    for module_info in pkgutil.walk_packages(contexts.__path__, "contexts."):
        if not module_info.name.endswith((".api", ".api.schemas", ".api.routes")):
            continue
        module = importlib.import_module(module_info.name)
        for name, value in vars(module).items():
            if isinstance(value, type) and issubclass(value, Schema) and value.__module__ == module.__name__:
                origin = f"{value.__module__}.{name}"
                if name in seen and seen[name] != origin:
                    duplicates.append(f"{name}: {seen[name]} and {origin}")
                seen.setdefault(name, origin)
    assert duplicates == []


# ST-ISO-06: cache keys name their organization, so one tenant can never read another's cached value. Every module
# that uses the cache is listed here with the key it builds; a new one fails until it is added.
CACHE_USERS = {
    "contexts/ai/application/answering.py": "the questions being answered, keyed by the organization in context",
    "contexts/analytics/application/refresh.py": "the pending-rebuild flag, keyed by the organization in context",
    "contexts/iam/policy.py": "the actor, keyed by organization, membership and permission version",
    "kernel/cache.py": "the cache backend itself, which keeps no key of its own",
    "kernel/ratelimit.py": "request counts by membership or organization id; requests in flight by organization id",
}


def test_ST_ISO_06_every_cache_key_names_its_organization() -> None:
    import uuid

    from contexts.ai.application import answering
    from contexts.analytics.application import refresh
    from contexts.iam.policy import actor_cache_key
    from contexts.tenancy import services as tenancy
    from kernel import ratelimit
    from kernel.tenancy import tenant_context

    users = sorted(
        str(p.relative_to(BACKEND))
        for folder in ("contexts", "kernel")
        for p in (BACKEND / folder).rglob("*.py")
        if "django.core.cache" in p.read_text()
    )
    assert users == sorted(CACHE_USERS)
    organization, membership = tenancy.create_organization("Cache Keys").id, uuid.uuid4()
    with tenant_context(organization):
        assert str(organization) in refresh._pending_key()
    assert actor_cache_key(organization, membership, 3) == f"ns:{organization}:actor:{membership}:v3"
    assert answering.slot_key(organization, 0) == f"ns:{organization}:ai:answering:0"
    assert ratelimit.in_flight_key(organization) == f"ns:{organization}:in-flight"
    assert ratelimit.waiting_key(organization) == f"ns:{organization}:in-flight-waiting"


def test_a_worker_process_started_fresh_knows_every_task() -> None:
    """On macOS a worker's pool processes start as fresh interpreters (billiard 4.3): they know only the tasks
    imported while Django starts, not what Celery's discovery finds. Every task must be among them (S1.13 part 3c:
    the export was refused as never registered)."""
    import os
    import subprocess
    import sys

    code = (
        "import django; django.setup()\n"
        "from celery import Celery\n"
        "fresh = Celery('fresh'); fresh.finalize(); known = set(fresh.tasks)\n"
        "from northstar.celery import app\n"
        "app.loader.import_default_modules()\n"
        "print(sorted(set(app.tasks) - known))\n"
    )
    env = {**os.environ, "DJANGO_SETTINGS_MODULE": "northstar.settings.test"}
    run = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, env=env, capture_output=True, text=True, check=True)  # noqa: S603
    assert run.stdout.strip().splitlines()[-1] == "[]"
