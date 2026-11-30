"""Test database lifecycle (S0.3): migrate as the owner role, run every test as the application role."""

import copy
from collections.abc import Iterator
from typing import Any

import pytest
from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.test.utils import setup_databases, teardown_databases


def _use_credentials(alias: str, user: str, password: str) -> None:
    connection = connections[alias]
    connection.close()
    connection.settings_dict["USER"] = user
    connection.settings_dict["PASSWORD"] = password


@pytest.fixture(scope="session")
def django_db_setup(
    request: pytest.FixtureRequest, django_test_environment: None, django_db_blocker: Any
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
        connections["owner"].close()
        connections["owner"].settings_dict = owner_settings
        _use_credentials("default", app_user, app_password)
    yield
    with django_db_blocker.unblock():
        with connections["owner"].cursor() as cursor:
            cursor.execute("SELECT count(*) FROM tenancy_organization")
            row = cursor.fetchone()
        leftover = row[0] if row else 0
        connections.close_all()
        _use_credentials("default", owner_user, owner_password)
        teardown_databases(old_config, verbosity=verbosity)
    # Tests that commit data (committed_orgs) must purge it, or later tests would see foreign rows.
    assert leftover == 0, f"{leftover} committed organizations were left behind by tests"


@pytest.fixture(autouse=True)
def _fresh_cache() -> None:
    """Rate-limit counters and cached actors live in Valkey (test database 15); every test starts clean."""
    cache.clear()
