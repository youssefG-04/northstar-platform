"""Local development: Postgres from infra/docker-compose.yml on 127.0.0.1:5433."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "dev-only-not-a-secret")
os.environ.setdefault("NS_DB_PASSWORD", "ns_app_dev")
os.environ.setdefault("NS_DB_OWNER_PASSWORD", "ns_owner_dev")
os.environ.setdefault("NS_S3_ACCESS_KEY", "ns-dev-access")  # infra/seaweedfs/s3.json (development only)
os.environ.setdefault("NS_S3_SECRET_KEY", "ns-dev-secret-not-for-production")

# Field-encryption keys spelling "dev-only-...-not-a-secret" in base64; never used outside dev.
os.environ.setdefault("NS_FIELD_KEYS", "dev1:ZGV2LW9ubHktZmllbGQta2V5LW5vdC1hLXNlY3JldCE=")  # gitleaks:allow
os.environ.setdefault("NS_FIELD_INDEX_KEY", "ZGV2LW9ubHktaW5kZXgta2V5LW5vdC1hLXNlY3JldCE=")  # gitleaks:allow
from .base import *  # noqa: F403

DEBUG = os.environ.get("NS_DEBUG", "1") == "1"  # the load tests run with it off, as a cell does (S1.13 part 3)
# The scanner reaches this machine as host.docker.internal (`make dast`, S1.13 part 2); never set otherwise.
ALLOWED_HOSTS = ["127.0.0.1", "localhost", *(h for h in os.environ.get("NS_DEV_EXTRA_HOSTS", "").split(",") if h)]
SESSION_COOKIE_SECURE = False  # plain http on localhost only
CSRF_COOKIE_SECURE = False
MFA_WEBAUTHN_ALLOW_INSECURE_ORIGIN = True

from .base import INSTALLED_APPS  # noqa: E402

INSTALLED_APPS = [*INSTALLED_APPS, "devtools"]  # e2e_reset and other development-only commands

# Browser tests may fix "now" per request (devtools/middleware.py); never outside development.
if os.environ.get("NS_ALLOW_FIXED_NOW") == "1":
    from .base import MIDDLEWARE

    MIDDLEWARE = ["devtools.middleware.FixedNow", *MIDDLEWARE]
