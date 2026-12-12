"""Test database lifecycle (S0.3): migrate as the owner role, run every test as the application role."""

import copy
from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

import psycopg
import pytest
from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.test.utils import setup_databases, teardown_databases

# ST-AUD-01: the audit coverage test watches the whole run (tests/audit_coverage.py)
from tests.audit_coverage import pytest_configure, pytest_configure_node, pytest_sessionfinish  # noqa: F401

if TYPE_CHECKING:
    from tests.support import World


def _use_credentials(alias: str, user: str, password: str) -> None:
    connection = connections[alias]
    connection.close()
    # A pool keeps the credentials it was created with: drop it so the next use builds one with the new role.
    connection.close_pool()  # type: ignore[attr-defined]  # PostgreSQL backend API
    connection.settings_dict["USER"] = user
    connection.settings_dict["PASSWORD"] = password


@pytest.fixture(scope="session")
def django_db_setup(
    request: pytest.FixtureRequest,
    django_test_environment: None,
    django_db_modify_db_settings: None,  # pytest-django: test_northstar_gw0, _gw1... per xdist worker
    django_db_blocker: Any,
) -> Iterator[None]:
    owner_user, owner_password = str(settings.DATABASES["owner"]["USER"]), str(settings.DATABASES["owner"]["PASSWORD"])
    app_user = connections["default"].settings_dict["USER"]
    app_password = connections["default"].settings_dict["PASSWORD"]
    verbosity = request.config.option.verbose
    with django_db_blocker.unblock():
        _use_credentials("default", owner_user, owner_password)
        old_config = setup_databases(verbosity=verbosity, interactive=False, serialized_aliases=set())
        # The mirror shares default's settings dict; give it its own copy that keeps the owner credentials.
        owner_settings = copy.deepcopy(connections["default"].settings_dict)
        owner_settings["TEST"] = {**owner_settings.get("TEST", {}), "MIRROR": "default"}
        # The owner alias never pools (settings.base): don't inherit default's pool with owner credentials.
        owner_settings["OPTIONS"] = {k: v for k, v in owner_settings.get("OPTIONS", {}).items() if k != "pool"}
        owner_settings["CONN_MAX_AGE"] = 0
        connections["owner"].close()
        connections["owner"].settings_dict = owner_settings
        _use_credentials("default", app_user, app_password)
    yield
    with django_db_blocker.unblock():
        with connections["owner"].cursor() as cursor:
            cursor.execute("SELECT count(*) FROM tenancy_organization")
            row = cursor.fetchone()
        leftover = row[0] if row else 0
        test_db = str(connections["default"].settings_dict["NAME"])
        connections.close_all()
        for alias in ("default", "owner"):
            connections[alias].close_pool()  # type: ignore[attr-defined]
        _release_pooler_connections(test_db)
        _use_credentials("default", owner_user, owner_password)
        teardown_databases(old_config, verbosity=verbosity)
    # Tests that commit data (committed_orgs) must purge it, or later tests would see foreign rows.
    assert leftover == 0, f"{leftover} committed organizations were left behind by tests"


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    """Rate-limit counters and cached actors live in Valkey (test database 15); every test starts clean."""
    cache.clear()


@pytest.fixture(scope="module")
def worlds(django_db_setup: None, django_db_blocker: Any) -> Iterator["tuple[World, World]"]:
    """Two complete organizations, committed once for a module. Each test's own changes are rolled back."""
    from tests.support import build_world, committed_orgs

    with committed_orgs() as orgs:
        with django_db_blocker.unblock():
            cache.clear()
            pair = build_world("Tenant A"), build_world("Tenant B")
            orgs.extend(w.organization_id for w in pair)
            connections.close_all()
        yield pair


def _release_pooler_connections(database: str) -> None:
    """Close the application role's remaining sessions on the test database so DROP DATABASE works.

    They are PgBouncer's idle server connections (transaction pooling keeps them) and, with Django's pool, a pooled
    connection kept after the test transaction's rollback. A role may terminate its own sessions; nothing else is
    touched.
    """
    app = connections["default"].settings_dict
    with psycopg.connect(
        host=str(app["HOST"]),
        port=str(app["PORT"]),
        dbname="postgres",
        user=str(app["USER"]),
        password=str(app["PASSWORD"]),
        autocommit=True,
    ) as conn:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND usename = current_user AND pid <> pg_backend_pid()",
            (database,),
        )


@pytest.fixture(scope="session", autouse=True)
def _test_bucket() -> Iterator[str]:
    """A bucket per test run in the local S3 (SeaweedFS; `make up`), emptied and removed afterwards."""
    from contexts.files import storage

    s3, name = storage.client(), storage.bucket()
    s3.create_bucket(Bucket=name)
    yield name
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=name):
        for item in page.get("Contents", []):
            s3.delete_object(Bucket=name, Key=item["Key"])
    s3.delete_bucket(Bucket=name)
