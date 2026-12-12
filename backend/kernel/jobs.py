"""Tenant-aware background tasks (ADR-0007; MULTI_TENANCY_DESIGN §4).

Every task payload carries organization_id; the task body runs inside tenant_context, so row-level security
applies to workers exactly as to requests. Tasks must be idempotent: delivery is at least once.
"""

import uuid
from collections.abc import Callable
from typing import Any

from celery import shared_task
from django.conf import settings

from .tenancy import TenantContextError, statement_timeout, tenant_context


def tenant_task(name: str, **options: Any) -> Callable[[Callable[..., Any]], Any]:
    """Register a Celery task that must be called with organization_id=... and runs in that tenant's context."""

    def decorator(func: Callable[..., Any]) -> Any:
        def run(*args: Any, organization_id: str | uuid.UUID | None = None, **kwargs: Any) -> Any:
            if organization_id is None:
                raise TenantContextError(f"task {name} requires organization_id")
            with tenant_context(organization_id):
                statement_timeout(settings.NS_JOB_STATEMENT_TIMEOUT_MS)
                return func(*args, **kwargs)

        run.__name__ = func.__name__
        run.__doc__ = func.__doc__
        return shared_task(name=name, **options)(run)  # queue: CELERY_TASK_ROUTES by name prefix

    return decorator
