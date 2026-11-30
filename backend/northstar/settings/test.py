"""Test settings (TEST_STRATEGY §2). Tests run as the application role (NOBYPASSRLS, owns nothing), like production.

tests/conftest.py creates test_northstar and runs migrations with the owner role, then switches the "default"
connection to the application role. The "owner" alias mirrors the test database and keeps owner credentials
(maintenance, outbox relay and committed fixtures in the isolation tests)."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ.setdefault("NS_DB_USER", "ns_app")
os.environ.setdefault("NS_DB_PASSWORD", "ns_app_dev")
os.environ.setdefault("NS_DB_OWNER_USER", "ns_owner")
os.environ.setdefault("NS_DB_OWNER_PASSWORD", "ns_owner_dev")

from .base import *  # noqa: F403
from .base import DATABASES, INSTALLED_APPS

DATABASES["owner"]["TEST"] = {"MIRROR": "default"}
INSTALLED_APPS = [*INSTALLED_APPS, "tests.isolation_app"]
NS_TENANT_RESOLVER = "tests.isolation_app.resolver.header_resolver"  # test-only; trusts a header
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed; never used outside tests
