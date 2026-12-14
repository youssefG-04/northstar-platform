"""Test settings (TEST_STRATEGY §2). Tests run as the application role (NOBYPASSRLS, owns nothing), like production.

tests/conftest.py creates test_northstar and runs migrations with the owner role, then switches the "default"
connection to the application role. The "owner" alias mirrors the test database and keeps owner credentials
(maintenance, outbox relay and committed fixtures in the isolation tests).

Under pytest-xdist each worker has its own database (test_northstar_gw0...), S3 bucket and Valkey database."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")
os.environ.setdefault("NS_DB_USER", "ns_app")
os.environ.setdefault("NS_DB_PASSWORD", "ns_app_dev")
os.environ.setdefault("NS_DB_OWNER_USER", "ns_owner")
os.environ.setdefault("NS_DB_OWNER_PASSWORD", "ns_owner_dev")
os.environ.setdefault("NS_S3_ACCESS_KEY", "ns-dev-access")
os.environ.setdefault("NS_S3_SECRET_KEY", "ns-dev-secret-not-for-production")
# A bucket per test process, created and emptied by tests/conftest.py. Set, not defaulted: pytest-xdist workers
# inherit the controller's environment, and each needs its own.
os.environ["NS_S3_BUCKET"] = f"ns-test-{os.getpid()}"

# Field-encryption keys spelling "test-only-...-not-a-secret" in base64; never used outside test.
os.environ.setdefault("NS_FIELD_KEYS", "test1:dGVzdC1vbmx5LWZpZWxkLWtleS1ub3QtYS1zZWNyZXQ=")  # gitleaks:allow
os.environ.setdefault("NS_FIELD_INDEX_KEY", "dGVzdC1vbmx5LWluZGV4LWtleS1ub3QtYS1zZWNyZXQ=")  # gitleaks:allow
from .base import *  # noqa: F403
from .base import DATABASES, INSTALLED_APPS

WORKER = os.environ.get("PYTEST_XDIST_WORKER", "")

DATABASES["owner"]["TEST"] = {"MIRROR": "default"}
INSTALLED_APPS = [*INSTALLED_APPS, "tests.isolation_app"]
# Speed: tests hash with MD5. tests/test_authn.py asserts the production list (base.PASSWORD_HASHERS) uses Argon2id.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
# Tasks run inline in tests (same thread and transaction). tests/test_worker.py exercises the real broker path.
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_TRANSPORT_OPTIONS = {**CELERY_BROKER_TRANSPORT_OPTIONS, "queue_name_prefix": "ns-test-"}  # noqa: F405
NS_EMAIL_DELIVERY_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
NS_AI_LOCAL_PROVIDER = "scripted"  # no model in tests: replies are queued by each test (contexts/ai/infrastructure)
NS_AI_CLAUDE_KEY = ""


def _cache_url() -> str:
    """Each pytest-xdist worker flushes its own Valkey database between tests (15, then 13 down to 7; 14 is e2e's)."""
    url = os.environ.get("NS_TEST_CACHE_URL", "redis://127.0.0.1:6379/15")
    if not WORKER.startswith("gw"):
        return url
    databases = (15, 13, 12, 11, 10, 9, 8, 7)
    index = int(WORKER[2:])
    if index >= len(databases):
        raise RuntimeError(f"at most {len(databases)} test workers have a cache database of their own")
    return f"{url.rsplit('/', 1)[0]}/{databases[index]}"


CACHES = {
    "default": {
        "BACKEND": "kernel.cache.TolerantRedisCache",  # as in a cell
        "LOCATION": _cache_url(),  # flushed between tests
        "KEY_PREFIX": "ns-test",
    }
}
# No network in tests: the breached-password validator gets a fake range fetcher (tests/support.py).
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {
        "NAME": "contexts.iam.passwords.BreachedPasswordValidator",
        "OPTIONS": {"fetcher": "tests.support.fake_pwned_range"},
    },
]
# Generated suites send hundreds of requests a minute as one person; tests/test_kernel.py checks the limits themselves.
NS_RATE_LIMITS = {"membership": 1_000_000, "organization": 1_000_000}
