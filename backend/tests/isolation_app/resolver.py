"""TEST-ONLY tenant resolver: trusts an X-Test-Org header. Never configured outside settings.test;
S0.4 replaces it with the session/membership resolver."""

import uuid

from django.http import HttpRequest


def header_resolver(request: HttpRequest) -> uuid.UUID | None:
    value = request.headers.get("X-Test-Org")
    return uuid.UUID(value) if value else None
