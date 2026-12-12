"""Tenant context (MULTI_TENANCY_DESIGN §3.3; spike rules R-1, R-2).

The tenant is carried by the PostgreSQL setting app.org_id, set ONLY transaction-locally with
set_config(..., true). Row-level-security policies read it with NULLIF(..., '') so a reset connection
fails closed (no rows) instead of erroring. Session-level SET is forbidden (Semgrep ns-tenant-context-session-level).
"""

import functools
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from django.conf import settings
from django.db import connections, transaction

SETTING = "app.org_id"


class TenantContextError(RuntimeError):
    """Raised when tenant-scoped work is attempted without (or with an invalid) tenant context."""


def as_organization_id(value: object) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    try:
        return uuid.UUID(str(value))
    except ValueError as exc:
        raise TenantContextError(f"invalid organization id {value!r}") from exc


def current_organization_id(using: str = "default") -> uuid.UUID | None:
    with connections[using].cursor() as cursor:
        cursor.execute("SELECT NULLIF(current_setting(%s, true), '')", [SETTING])
        row = cursor.fetchone()
    return uuid.UUID(row[0]) if row and row[0] else None


def require_organization_id(using: str = "default") -> uuid.UUID:
    organization_id = current_organization_id(using)
    if organization_id is None:
        raise TenantContextError("no tenant context: wrap the work in tenant_context(organization_id)")
    return organization_id


@contextmanager
def tenant_context(organization_id: object, using: str = "default") -> Iterator[uuid.UUID]:
    """Run the block in a transaction (or a savepoint, when nested) whose tenant is organization_id.

    Top level: one query; COMMIT/ROLLBACK discards the setting. Nested: the previous value is restored on
    success, so sequential contexts inside one outer transaction do not leak into each other; on error the
    savepoint rollback reverts the setting.
    """
    organization = as_organization_id(organization_id)
    connection = connections[using]
    nested = connection.in_atomic_block
    with transaction.atomic(using=using):
        previous = ""
        with connection.cursor() as cursor:
            if nested:
                cursor.execute("SELECT current_setting(%s, true)", [SETTING])
                row = cursor.fetchone()
                previous = (row[0] if row else None) or ""
            cursor.execute("SELECT set_config(%s, %s, true)", [SETTING, str(organization)])
        yield organization
        if nested and not connection.needs_rollback:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config(%s, %s, true)", [SETTING, previous])


def statement_timeout(milliseconds: int, using: str = "default") -> None:
    """Cancel any statement of the current transaction that runs longer (ST-DOS-01): 5 s for a request, 60 s for a
    job (BACKEND_ARCHITECTURE §13). Transaction-local, so it holds through PgBouncer's transaction pooling."""
    with connections[using].cursor() as cursor:
        cursor.execute("SELECT set_config('statement_timeout', %s, true)", [f"{int(milliseconds)}ms"])


def tenant_job[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    """Decorator for background work: the payload MUST carry organization_id (MULTI_TENANCY_DESIGN §4)."""

    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        organization_id = kwargs.get("organization_id")
        if organization_id is None:
            raise TenantContextError(f"{func.__qualname__} requires an organization_id keyword argument")
        with tenant_context(organization_id):
            statement_timeout(settings.NS_JOB_STATEMENT_TIMEOUT_MS)
            return func(*args, **kwargs)

    return wrapper
