"""Session binding and session security (MULTI_TENANCY_DESIGN §2; SECURITY_ARCHITECTURE §4; ST-AUTHN-06).

A session is bound to ONE membership. The binding is written only after the membership was verified for the signed-in
identity, so the tenant resolver can trust it; client-supplied organization ids are never used directly.

- Absolute timeout: 12 h after sign-in. Idle timeout: 30 min for privileged memberships, 8 h otherwise.
- Every change to a membership's roles, classes or status bumps its authz_version; a session bound to an older
  version is ended on its next request (revocation on role change).
"""

import time
import uuid
from collections.abc import Callable

from django.conf import settings
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponseBase

from kernel.problems import Problem, problem_response

MEMBERSHIP = "ns.membership_id"
ORGANIZATION = "ns.organization_id"
VERSION = "ns.authz_version"
STARTED = "ns.started_at"
LAST_SEEN = "ns.last_seen"
IDLE_LIMIT = "ns.idle_limit"
LAST_SEEN_WRITE_INTERVAL = 60


def bind(request: HttpRequest, membership_id: uuid.UUID, organization_id: uuid.UUID, version: int) -> None:
    request.session.cycle_key()  # new session id whenever the authorization context changes
    request.session[MEMBERSHIP] = str(membership_id)
    request.session[ORGANIZATION] = str(organization_id)
    request.session[VERSION] = version


def unbind(request: HttpRequest) -> None:
    for key in (MEMBERSHIP, ORGANIZATION, VERSION, IDLE_LIMIT):
        request.session.pop(key, None)


def mark_signed_in(request: HttpRequest) -> None:
    now = time.time()
    request.session[STARTED] = now
    request.session[LAST_SEEN] = now


def session_tenant_resolver(request: HttpRequest) -> uuid.UUID | None:
    if not request.user.is_authenticated:
        return None
    organization = request.session.get(ORGANIZATION)
    return uuid.UUID(organization) if organization else None


def is_api(request: HttpRequest) -> bool:
    return request.path.startswith(tuple(settings.NS_TENANT_PATH_PREFIXES))


class SessionSecurityMiddleware:
    """Absolute and idle timeouts for every signed-in request (after AuthenticationMiddleware)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if request.user.is_authenticated:
            now = time.time()
            started: float | None = request.session.get(STARTED)
            idle_limit = float(request.session.get(IDLE_LIMIT, settings.NS_SESSION_IDLE_SECONDS))
            if started is None:
                mark_signed_in(request)
                return self.get_response(request)
            last_seen = float(request.session.get(LAST_SEEN) or started)
            if now - started > settings.NS_SESSION_ABSOLUTE_SECONDS or now - last_seen > idle_limit:
                logout(request)
                if is_api(request):
                    return problem_response(request, Problem("auth.session_expired"))
            elif now - last_seen > LAST_SEEN_WRITE_INTERVAL:
                request.session[LAST_SEEN] = now
        return self.get_response(request)


class ActorMiddleware:
    """Loads the bound membership inside the tenant transaction (after TenantTransactionMiddleware)."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        request.actor = None  # type: ignore[attr-defined]
        membership_id = request.session.get(MEMBERSHIP) if request.user.is_authenticated else None
        if membership_id and is_api(request):
            from allauth.mfa.utils import is_mfa_enabled

            from .models import Membership
            from .policy import load_actor

            membership = Membership.objects.filter(id=membership_id).first()
            if (
                membership is None
                or membership.identity_id != request.user.pk
                or membership.status != Membership.Status.ACTIVE
                or membership.authz_version != request.session.get(VERSION)
            ):
                logout(request)
                return problem_response(request, Problem("auth.session_expired"))
            actor = load_actor(membership, mfa_enabled=is_mfa_enabled(request.user))
            request.actor = actor  # type: ignore[attr-defined]
            limit = (
                settings.NS_SESSION_IDLE_SECONDS_PRIVILEGED if actor.requires_mfa else settings.NS_SESSION_IDLE_SECONDS
            )
            if request.session.get(IDLE_LIMIT) != limit:
                request.session[IDLE_LIMIT] = limit
        return self.get_response(request)
