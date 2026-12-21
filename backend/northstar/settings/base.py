"""Settings shared by every environment. Secrets and endpoints come from the environment (SECURITY_ARCHITECTURE §6)."""

import os
from pathlib import Path

from celery.schedules import crontab
from django.core.exceptions import ImproperlyConfigured

from kernel.db import reset_session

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
    "django.contrib.auth",
    "django.contrib.sessions",
    "kernel",
    "contexts.tenancy",
    "contexts.iam",
    "contexts.files",
    "contexts.notifications",
    "contexts.org",
    "contexts.approvals",
    "contexts.crm",
    "contexts.finance",
    "contexts.commercial",
    "contexts.people",
    "contexts.delivery",
    "contexts.resourcing",
    "contexts.expenses",
    "contexts.billing",
    "contexts.portal",
    "contexts.analytics",
    "contexts.ai",
    "contexts.automations",
    "contexts.subscription",
    "contexts.lifecycle",
    "contexts.onboarding",
    "contexts.migration",
    "allauth",
    "allauth.account",
    "allauth.headless",
    "allauth.usersessions",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",  # Accept-Language: e-mails and messages in the user's language
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "contexts.iam.session.SessionSecurityMiddleware",
    "kernel.ratelimit.RateLimitMiddleware",
    "kernel.middleware.TenantTransactionMiddleware",
    "contexts.iam.session.ActorMiddleware",
]

# Tenancy kernel (S0.3) and session binding (S0.4). The resolver reads the membership bound to the session; it is
# applied to API paths only (authentication endpoints never touch tenant data). NS_APP_DB_ROLE is the NOBYPASSRLS
# role that the grants migration gives DML on owner-created tables.
NS_TENANT_RESOLVER = "contexts.iam.session.session_tenant_resolver"
NS_TENANT_PATH_PREFIXES = ("/api/",)
NS_APP_DB_ROLE = env("NS_APP_DB_ROLE", "ns_app")
# ST-DOS-01: requests per minute (kernel/ratelimit.py) and the longest a statement may run (BACKEND_ARCHITECTURE §13).
NS_RATE_KEYS = "contexts.iam.session.rate_keys"
NS_RATE_LIMITS = {"membership": int(env("NS_RATE_MEMBERSHIP", "1200")), "organization": int(env("NS_RATE_ORG", "6000"))}
# ST-DOS-02: requests one organization may have served at once across the cell, and waiting for a place (kernel/
# ratelimit.py); 0 is off. Cells set 4 and 4 (S1.13 part 3c, ADR-0055).
NS_ORG_IN_FLIGHT = int(env("NS_ORG_IN_FLIGHT", "0"))
NS_ORG_WAITING = int(env("NS_ORG_WAITING", "8"))
NS_ORG_WAIT_SECONDS = float(env("NS_ORG_WAIT_SECONDS", "2"))
NS_STATEMENT_TIMEOUT_MS = int(env("NS_STATEMENT_TIMEOUT_MS", "5000"))
NS_JOB_STATEMENT_TIMEOUT_MS = int(env("NS_JOB_STATEMENT_TIMEOUT_MS", "60000"))
NS_FRONTEND_URL = env("NS_FRONTEND_URL", "http://localhost:5173")
NS_PORTAL_URL = env("NS_PORTAL_URL", "http://localhost:5174")  # the client portal, its own site

# Identity (ADR-0013; SECURITY_ARCHITECTURE §4) ------------------------------------------------------------------
AUTH_USER_MODEL = "iam.Identity"
AUTHENTICATION_BACKENDS = ["allauth.account.auth_backends.AuthenticationBackend"]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",  # Argon2id
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",  # verifies hashes imported from elsewhere; rehashed on login
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "contexts.iam.passwords.BreachedPasswordValidator"},
]

# Server-side sessions in PostgreSQL (ADR-0008: never only in the cache). Cookie lifetime = absolute timeout.
SESSION_ENGINE = "django.contrib.sessions.backends.db"
NS_SESSION_ABSOLUTE_SECONDS = 12 * 3600
NS_SESSION_IDLE_SECONDS = 8 * 3600
NS_SESSION_IDLE_SECONDS_PRIVILEGED = 30 * 60
SESSION_COOKIE_AGE = NS_SESSION_ABSOLUTE_SECONDS
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"

# Cache, rate limits and short-lived state on Valkey (ADR-0008). Keys are prefixed; nothing here is a system of record.
CACHES = {
    "default": {
        "BACKEND": "kernel.cache.TolerantRedisCache",  # never takes a request down when Valkey is (ADR-0056)
        "LOCATION": env("NS_CACHE_URL", "redis://127.0.0.1:6379/0"),
        "KEY_PREFIX": "ns",
        "TIMEOUT": 300,
        "OPTIONS": {"socket_timeout": 0.5, "socket_connect_timeout": 0.5},
    }
}

# django-allauth, headless (single-page apps call /_allauth/browser/v1/...).
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_PREVENT_ENUMERATION = True  # ST-AUTHN-03: identical responses for known and unknown addresses
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = True  # both paths send exactly one email (same work, same timing profile)
ACCOUNT_REAUTHENTICATION_TIMEOUT = 300  # step-up window (N-23)
# ST-AUTHN-01: failed logins limited to 10/min per IP and 5 per account per 5 min (Valkey, so shared by all instances).
ACCOUNT_RATE_LIMITS = {"login_failed": "10/m/ip,5/300s/key"}
ACCOUNT_LOGOUT_ON_PASSWORD_CHANGE = False  # the session is rotated instead
HEADLESS_ONLY = True
HEADLESS_CLIENTS = ("browser",)
HEADLESS_FRONTEND_URLS = {
    "account_confirm_email": NS_FRONTEND_URL + "/account/verify-email/{key}",
    "account_reset_password_from_key": NS_FRONTEND_URL + "/account/password/reset/{key}",
    "account_signup": NS_FRONTEND_URL + "/account/signup",
}
DEFAULT_FROM_EMAIL = env("NS_EMAIL_FROM", "Northstar <no-reply@northstar.invalid>")

# E-mail goes through the worker (kernel.mail); the worker delivers over SMTP (Mailpit locally, SES SMTP in cells).
EMAIL_BACKEND = "kernel.mail.QueuedEmailBackend"
NS_EMAIL_DELIVERY_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("NS_SMTP_HOST", "127.0.0.1")
EMAIL_PORT = int(env("NS_SMTP_PORT", "1025"))
EMAIL_HOST_USER = env("NS_SMTP_USER", "")
EMAIL_HOST_PASSWORD = env("NS_SMTP_PASSWORD", "")
EMAIL_USE_TLS = env("NS_SMTP_TLS", "0") == "1"
EMAIL_TIMEOUT = 10

# Files (ADR-0009): S3-compatible storage (SeaweedFS locally; S3 + SSE-KMS in cells), ClamAV scanning.
NS_S3_ENDPOINT_URL = env("NS_S3_ENDPOINT_URL", "http://127.0.0.1:8333")  # empty in cells: AWS endpoints
NS_S3_REGION = env("NS_S3_REGION", "us-east-1")
NS_S3_BUCKET = env("NS_S3_BUCKET", "northstar-dev")
NS_S3_ACCESS_KEY = env("NS_S3_ACCESS_KEY", "")  # empty in cells: the task role's credentials
NS_S3_SECRET_KEY = env("NS_S3_SECRET_KEY", "")
NS_S3_SSE = env("NS_S3_SSE", "")  # "aws:kms" in cells
NS_S3_KMS_KEY_ID = env("NS_S3_KMS_KEY_ID", "")
# Field-level encryption of national ID and passport numbers (ADR-0031): "key-id:base64-32-byte-key,..." (first
# encrypts, all decrypt) and a separate 32-byte key for the duplicate-finding blind index. From the secrets manager.
NS_FIELD_KEYS = env("NS_FIELD_KEYS", "")
NS_FIELD_INDEX_KEY = env("NS_FIELD_INDEX_KEY", "")
NS_CLAMAV_HOST = env("NS_CLAMAV_HOST", "127.0.0.1")
NS_CLAMAV_PORT = int(env("NS_CLAMAV_PORT", "3310"))
NS_FILE_MAX_BYTES = int(env("NS_FILE_MAX_BYTES", str(25 * 1024 * 1024)))  # per-plan limits come with entitlements
NS_FILE_UPLOAD_SECONDS = 600
NS_FILE_DOWNLOAD_SECONDS = 300  # ADR-0009: at most 5 minutes (also capped in code)
NS_FILE_ZIP_MAX_UNCOMPRESSED = 200 * 1024 * 1024
NS_FILE_ZIP_MAX_RATIO = 100
NS_FILE_ZIP_MAX_ENTRIES = 10_000

# Background jobs (ADR-0007): Celery over SQS (ElasticMQ locally). JSON only; acks after the task finishes so a
# crashed worker's task is redelivered (tasks are idempotent); one message prefetched at a time.
# The accredited e-invoicing provider's adapter (ADR-0018). Empty: finance registers documents by hand.
NS_EINVOICE_PROVIDER = env("NS_EINVOICE_PROVIDER", "")

# The AI assistant (S1.11, ADR-0015, ADR-0043, ADR-0045). "local" is served by NS_AI_LOCAL_PROVIDER: "ollama" (an
# open-weights model on this machine), "rehearsal" (no model: browser tests and demos) or "scripted" (unit tests).
# Claude is offered to tenants only when NS_AI_CLAUDE_KEY is set. NS_AI_OFF=1 turns the assistant off everywhere.
NS_AI_LOCAL_PROVIDER = env("NS_AI_LOCAL_PROVIDER", "ollama")
NS_AI_LOCAL_URL = env("NS_AI_LOCAL_URL", "http://127.0.0.1:11434")
NS_AI_LOCAL_MODEL = env("NS_AI_LOCAL_MODEL", "qwen3:8b")
NS_AI_LOCAL_VISION_MODEL = env("NS_AI_LOCAL_VISION_MODEL", "qwen3-vl:8b")  # reads receipts (S1.11 part 3)
# Tesseract reads a receipt's text when no model does; empty turns that off. The image installs it (backend/Dockerfile).
NS_AI_OCR_COMMAND = env("NS_AI_OCR_COMMAND", "tesseract")
NS_AI_CLAUDE_KEY = env("NS_AI_CLAUDE_KEY", "")
NS_AI_CLAUDE_MODEL = env("NS_AI_CLAUDE_MODEL", "claude-opus-5-5")
NS_AI_TIMEOUT_SECONDS = float(env("NS_AI_TIMEOUT_SECONDS", "120"))
NS_AI_QUESTIONS_PER_SEAT = int(env("NS_AI_QUESTIONS_PER_SEAT", "40"))  # the monthly fair-use allowance, pooled
NS_AI_AT_ONCE = int(env("NS_AI_AT_ONCE", "3"))  # ST-DOS-02: questions one organization may have answered at once
NS_AI_REHEARSAL_SECONDS = float(env("NS_AI_REHEARSAL_SECONDS", "0"))  # how long each rehearsal reply takes (load tests)
NS_AI_OFF = env("NS_AI_OFF", "0") == "1"
# Answers are worked out by a worker on the `ai` queue (the request only saves the question). The browser tests run no
# worker: NS_AI_ANSWER_INLINE=1 answers in the API process right after the question is committed.
NS_AI_ANSWER_INLINE = env("NS_AI_ANSWER_INLINE", "0") == "1"

# ST-SEC-02: every log line is scrubbed of personal data (kernel/logs.py); workers keep this configuration.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"scrub": {"()": "kernel.logs.ScrubFilter"}},
    "formatters": {"line": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "filters": ["scrub"], "formatter": "line"}},
    "root": {"handlers": ["console"], "level": env("NS_LOG_LEVEL", "INFO")},
    "loggers": {"django": {"handlers": ["console"], "level": "INFO", "propagate": False}},
}
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
CELERY_BROKER_URL = env("NS_BROKER_URL", "sqs://local:local@127.0.0.1:9324")
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "region": env("NS_SQS_REGION", "elasticmq"),
    "is_secure": env("NS_SQS_SECURE", "0") == "1",
    "queue_name_prefix": env("NS_QUEUE_PREFIX", "ns-dev-"),
    "visibility_timeout": 900,
    "wait_time_seconds": 10,
    "polling_interval": 1,
}
CELERY_TASK_DEFAULT_QUEUE = "default"
# BACKEND_ARCHITECTURE §8: every queue a task is routed to. A worker started with `-Q` must list them all (Procfile.dev,
# the Makefile, infra workers): a queue no worker reads keeps its jobs forever. `ai` holds the assistant's answers,
# which take minutes, so they never wait behind (or hold up) e-mail and events.
NS_QUEUES = ("default", "notify", "files", "einvoice", "ai")
CELERY_TASK_ROUTES = {  # by task-name prefix
    "files.*": {"queue": "files"}, "notify.*": {"queue": "notify"}, "einvoice.*": {"queue": "einvoice"},
    "ai.*": {"queue": "ai"},
}  # fmt: skip
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_RESULT_BACKEND = None
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
# S1.10: one beat entry; kernel.run_daily queues each registered daily job per organization (kernel/schedule.py).
# 01:00 UTC is the same calendar day in Egypt and the Gulf. Production runs exactly one `celery beat`.
CELERY_BEAT_SCHEDULE = {"daily": {"task": "kernel.run_daily", "schedule": crontab(hour=1, minute=0)}}

ROOT_URLCONF = "northstar.urls"
# Templates render e-mails only (allauth account e-mails); the UI is the single-page app (ADR-0004).
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    }
]
WSGI_APPLICATION = "northstar.wsgi.application"
ASGI_APPLICATION = "northstar.asgi.application"


# Connection pooling (ADR-0023): Django's psycopg pool per process, with a reset hook; PgBouncer (transaction mode)
# in front of PostgreSQL in each cell. Behind PgBouncer, server-side cursors must be off.
NS_DB_POOL = env("NS_DB_POOL", "1") == "1"
DISABLE_SERVER_SIDE_CURSORS = env("NS_DB_TRANSACTION_POOLER", "0") == "1"


def _db(
    user_var: str,
    password_var: str,
    default_user: str,
    *,
    pool: bool,
    host_var: str = "NS_DB_HOST",
    port_var: str = "NS_DB_PORT",
) -> dict[str, object]:
    options: dict[str, object] = {"application_name": "northstar"}
    if pool:
        options["pool"] = {
            "min_size": int(env("NS_DB_POOL_MIN", "2")),
            "max_size": int(env("NS_DB_POOL_MAX", "10")),
            "timeout": 10,
            "reset": reset_session,
        }
    return {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": env(host_var, env("NS_DB_HOST", "127.0.0.1")),
        "PORT": env(port_var, env("NS_DB_PORT", "5433")),
        "NAME": env("NS_DB_NAME", "northstar"),
        "USER": env(user_var, default_user),
        "PASSWORD": env(password_var),
        "CONN_MAX_AGE": 0 if pool else 60,  # the pool owns connection lifetime
        "OPTIONS": options,
    }


# "default" is the application role (NOBYPASSRLS, owns nothing); "owner" runs migrations (MULTI_TENANCY_DESIGN §3.1).
# In a cell the application role goes through PgBouncer and the owner straight to PostgreSQL (NS_DB_OWNER_HOST,
# ADR-0042); locally both use NS_DB_HOST.
DATABASES = {
    "default": _db("NS_DB_USER", "NS_DB_PASSWORD", "ns_app", pool=NS_DB_POOL),
    "owner": _db(
        "NS_DB_OWNER_USER",
        "NS_DB_OWNER_PASSWORD",
        "ns_owner",
        pool=False,
        host_var="NS_DB_OWNER_HOST",
        port_var="NS_DB_OWNER_PORT",
    ),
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

# CSV imports arrive as JSON (2 MB of CSV at most, crm.domain.csv_format); allow for JSON escaping.
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
