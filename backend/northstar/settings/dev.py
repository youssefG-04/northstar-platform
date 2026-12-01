"""Local development: Postgres from infra/docker-compose.yml on 127.0.0.1:5433."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "dev-only-not-a-secret")
os.environ.setdefault("NS_DB_PASSWORD", "ns_app_dev")
os.environ.setdefault("NS_DB_OWNER_PASSWORD", "ns_owner_dev")
os.environ.setdefault("NS_S3_ACCESS_KEY", "ns-dev-access")  # infra/seaweedfs/s3.json (development only)
os.environ.setdefault("NS_S3_SECRET_KEY", "ns-dev-secret-not-for-production")

from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]
SESSION_COOKIE_SECURE = False  # plain http on localhost only
CSRF_COOKIE_SECURE = False
MFA_WEBAUTHN_ALLOW_INSECURE_ORIGIN = True

from .base import INSTALLED_APPS  # noqa: E402

INSTALLED_APPS = [*INSTALLED_APPS, "devtools"]  # e2e_reset and other development-only commands
