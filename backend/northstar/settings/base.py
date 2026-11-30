"""Settings shared by every environment. Secrets and endpoints come from the environment (SECURITY_ARCHITECTURE §6)."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if value is None:
        raise ImproperlyConfigured(f"Missing required environment variable {name}")
    return value


SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS: list[str] = [h for h in env("DJANGO_ALLOWED_HOSTS", "").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "kernel",
    "contexts.tenancy",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "kernel.middleware.TenantTransactionMiddleware",
]

# Tenancy kernel (S0.3). The resolver maps an authenticated request to its organization; S0.4 adds membership-based
# resolution. NS_APP_DB_ROLE is the NOBYPASSRLS role that the grants migration gives DML on owner-created tables.
NS_TENANT_RESOLVER = "kernel.middleware.no_tenant"
NS_APP_DB_ROLE = env("NS_APP_DB_ROLE", "ns_app")

ROOT_URLCONF = "northstar.urls"
WSGI_APPLICATION = "northstar.wsgi.application"
ASGI_APPLICATION = "northstar.asgi.application"


def _db(user_var: str, password_var: str, default_user: str) -> dict[str, object]:
    return {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": env("NS_DB_HOST", "127.0.0.1"),
        "PORT": env("NS_DB_PORT", "5433"),
        "NAME": env("NS_DB_NAME", "northstar"),
        "USER": env(user_var, default_user),
        "PASSWORD": env(password_var),
        "CONN_MAX_AGE": 60,
        "OPTIONS": {"application_name": "northstar"},
    }


# "default" is the application role (NOBYPASSRLS, owns nothing); "owner" runs migrations (MULTI_TENANCY_DESIGN §3.1).
DATABASES = {
    "default": _db("NS_DB_USER", "NS_DB_PASSWORD", "ns_app"),
    "owner": _db("NS_DB_OWNER_USER", "NS_DB_OWNER_PASSWORD", "ns_owner"),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "en"
LANGUAGES = [("en", "English"), ("ar", "العربية")]
USE_I18N = True
TIME_ZONE = "UTC"  # store UTC; tenant/legal-entity timezone is applied at the edges (ADR-0021)
USE_TZ = True

# Security headers (SC-11, ST-WEB-03); TLS-related flags are tightened in production settings.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
