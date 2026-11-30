"""Test settings. pytest-django creates test_northstar using the owner role (CREATEDB).
Switching tests to the application role against owner-run migrations is part of slice S0.3 (tenancy kernel)."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ.setdefault("NS_DB_OWNER_PASSWORD", "ns_owner_dev")
os.environ.setdefault("NS_DB_USER", "ns_owner")
os.environ.setdefault("NS_DB_PASSWORD", "ns_owner_dev")

from .base import *  # noqa: F403
from .base import DATABASES

DATABASES["owner"]["TEST"] = {"MIRROR": "default"}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # speed; never used outside tests
