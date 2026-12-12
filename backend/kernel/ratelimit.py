"""API rate limits per membership and per organization (ST-DOS-01; MULTI_TENANCY_DESIGN §5, SECURITY_CONTROLS SC-09).

Fixed one-minute windows counted in Valkey. One person cannot flood the API, and one organization cannot take more
than its share. Logins have their own, stricter limits (allauth, ST-AUTHN-01); exports run one at a time and AI
questions have a monthly cap. When Valkey cannot be reached the request goes through: a limit protects the service
and never takes it down.
"""

import logging
import time
import uuid
from collections.abc import Callable, Iterable

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponseBase
from django.utils.module_loading import import_string

from .problems import Problem, problem_response

log = logging.getLogger(__name__)
WINDOW = 60  # seconds
Keys = Callable[[HttpRequest], Iterable[tuple[str, uuid.UUID]]]  # ("membership" | "organization", id)


def over(keys: Iterable[tuple[str, uuid.UUID]], now: float | None = None) -> int | None:
    """Count one request for each key; the seconds until the window ends when one is over its limit."""
    limits: dict[str, int] = settings.NS_RATE_LIMITS
    moment = time.time() if now is None else now
    window = int(moment // WINDOW)
    blocked = False
    try:
        for scope, key in keys:
            name = f"rate:{scope}:{key}:{window}"
            cache.add(name, 0, WINDOW + 5)
            if cache.incr(name) > limits[scope]:
                blocked = True
    except Exception:
        log.warning("rate limiter unavailable", exc_info=True)
        return None
    return int(WINDOW - moment % WINDOW) + 1 if blocked else None


class RateLimitMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response
        self.keys: Keys = import_string(settings.NS_RATE_KEYS)

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if request.path.startswith(tuple(settings.NS_TENANT_PATH_PREFIXES)):
            wait = over(self.keys(request))
            if wait is not None:
                response = problem_response(request, Problem("rate_limited"))
                response["Retry-After"] = str(wait)
                return response
        return self.get_response(request)
