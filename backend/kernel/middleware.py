"""Request tenant transaction (BACKEND_ARCHITECTURE §4).

A resolver maps the authenticated request to its bound organization (S0.4 provides the membership-based
resolver; client-supplied tenant ids are never trusted in production). Without an organization the request runs
with no tenant context, so row-level security returns nothing and rejects writes (fail closed).

The whole request runs in one transaction. Responses with status >= 400 roll it back, because the API layer turns
handler exceptions into responses and partial writes must not commit. Streaming bodies are produced after the
transaction ends and therefore see no tenant data.
"""

import uuid
from collections.abc import Callable

from django.conf import settings
from django.db import transaction
from django.http import HttpRequest, HttpResponseBase
from django.utils.module_loading import import_string

from .tenancy import statement_timeout, tenant_context

Resolver = Callable[[HttpRequest], uuid.UUID | None]


def no_tenant(request: HttpRequest) -> uuid.UUID | None:
    return None


class TenantTransactionMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response
        self.resolve: Resolver = import_string(settings.NS_TENANT_RESOLVER)

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        prefixes = tuple(getattr(settings, "NS_TENANT_PATH_PREFIXES", ("/",)))
        organization_id = self.resolve(request) if request.path.startswith(prefixes) else None
        request.organization_id = organization_id  # type: ignore[attr-defined]
        if organization_id is None:
            return self.get_response(request)
        with tenant_context(organization_id):
            statement_timeout(settings.NS_STATEMENT_TIMEOUT_MS)
            response = self.get_response(request)
            if response.status_code >= 400:
                transaction.set_rollback(True)
            return response
