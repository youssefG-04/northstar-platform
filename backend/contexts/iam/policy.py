"""The policy module (ADR-0014; SECURITY_ARCHITECTURE §5): can, scope_filter, visible_fields, sod_check.

Every API operation is wrapped by exactly one of the decorators at the bottom of this file; the architecture tests
fail CI otherwise, and the matrix tests read the declared permission. Order of checks for a protected operation:
authenticated -> organization bound -> MFA enrolled when required -> permission held -> step-up (when declared).
All of them run before any record is looked up, so the status never depends on whether a record exists.
"""

import functools
import time
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from django.core.cache import cache
from django.db import models
from django.http import HttpRequest

from kernel import entitlements
from kernel.problems import Problem

from .catalogue import MFA_CLASSES, PRIVILEGED_ROLES

STEP_UP_SECONDS = 300  # SECURITY_ARCHITECTURE §4: re-authentication within 5 minutes
ACTOR_CACHE_SECONDS = 300


@dataclass(frozen=True)
class Actor:
    identity_id: uuid.UUID
    membership_id: uuid.UUID
    organization_id: uuid.UUID
    member_type: str
    roles: frozenset[str]
    grants: dict[str, frozenset[str]]  # permission -> scopes
    classes: frozenset[str]
    authz_version: int
    mfa_enabled: bool = False
    extras: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def is_owner(self) -> bool:
        return "owner" in self.roles

    @property
    def requires_mfa(self) -> bool:
        support = self.member_type == "support"  # SOD-7: a Northstar operator always signs in with MFA
        return support or bool(self.roles & PRIVILEGED_ROLES) or bool(self.classes & MFA_CLASSES)

    def scopes(self, permission: str) -> frozenset[str]:
        return self.grants.get(permission, frozenset())


def actor_cache_key(organization_id: uuid.UUID, membership_id: uuid.UUID, authz_version: int) -> str:
    # Tenant- and membership-prefixed (ADR-0008); the version makes every grant change a cache miss.
    return f"ns:{organization_id}:actor:{membership_id}:v{authz_version}"


def load_actor(membership: Any, *, mfa_enabled: bool) -> Actor:
    from .models import MembershipClassGrant, MembershipRole, RoleTemplateGrant

    if membership.type == "support":  # SOD-7: fixed read-only grants, no role, no class
        from .catalogue import SUPPORT_GRANTS

        return Actor(
            identity_id=membership.identity_id,
            membership_id=membership.id,
            organization_id=membership.organization_id,
            member_type=membership.type,
            roles=frozenset(),
            grants=dict(SUPPORT_GRANTS),
            classes=frozenset(),
            authz_version=membership.authz_version,
            mfa_enabled=mfa_enabled,
        )
    key = actor_cache_key(membership.organization_id, membership.id, membership.authz_version)
    cached = cache.get(key)
    if cached is None:
        template_ids = list(MembershipRole.objects.filter(membership=membership).values_list("template_id", flat=True))
        roles: set[str] = set()
        classes: set[str] = set()
        grants: dict[str, set[str]] = {}
        from .models import RoleTemplate

        for template in RoleTemplate.objects.filter(id__in=template_ids).only("key", "classes"):
            roles.add(template.key)
            classes.update(template.classes)
        for permission, scope in RoleTemplateGrant.objects.filter(template_id__in=template_ids).values_list(
            "permission", "scope"
        ):
            grants.setdefault(permission, set()).add(scope)
        classes.update(MembershipClassGrant.objects.filter(membership=membership).values_list("data_class", flat=True))
        cached = {
            "roles": sorted(roles),
            "classes": sorted(classes),
            "grants": {p: sorted(s) for p, s in grants.items()},
        }
        cache.set(key, cached, ACTOR_CACHE_SECONDS)
    return Actor(
        identity_id=membership.identity_id,
        membership_id=membership.id,
        organization_id=membership.organization_id,
        member_type=membership.type,
        roles=frozenset(cached["roles"]),
        grants={p: frozenset(s) for p, s in cached["grants"].items()},
        classes=frozenset(cached["classes"]),
        authz_version=membership.authz_version,
        mfa_enabled=mfa_enabled,
    )


# can / scope_filter ------------------------------------------------------------------------------------------------

ScopeResolver = Callable[[Actor], models.Q]
_SCOPE_RESOLVERS: dict[tuple[str, str], ScopeResolver] = {}
_OBJECT_CHECKS: dict[tuple[str, str], Callable[[Actor, Any], bool]] = {}


def register_scope(model: type[models.Model] | str, scope: str, resolver: ScopeResolver) -> None:
    """Modules teach the policy how a scope (D, T, P, C, O...) filters their model, as a SQL expression (R-5).

    A context that defines a scope for another context's model (delivery's P, "assigned projects") names it by its
    label ("crm.company"), so it need not import that context's persistence. Each pair has exactly one owner."""
    key = (model.lower() if isinstance(model, str) else model._meta.label_lower, scope)
    if key in _SCOPE_RESOLVERS:
        raise ValueError(f"Scope {scope} of {key[0]} is already defined.")
    _SCOPE_RESOLVERS[key] = resolver


def scope_filter(actor: Actor, permission: str, model: type[models.Model]) -> models.Q:
    """A database filter for list queries. No grant, or a scope the model has no resolver for, matches nothing."""
    q = models.Q(pk__in=[])
    for scope in sorted(actor.scopes(permission)):
        if scope == "A":
            return models.Q()
        resolver = _SCOPE_RESOLVERS.get((model._meta.label_lower, scope))
        if resolver is not None:
            q |= resolver(actor)
    return q


def can(actor: Actor, permission: str, resource: models.Model | None = None) -> bool:
    scopes = actor.scopes(permission)
    if not scopes:
        return False
    if resource is None or "A" in scopes:
        return True
    model = type(resource)
    return model._default_manager.filter(scope_filter(actor, permission, model), pk=resource.pk).exists()


def can_annotation(actor: Actor, permission: str, model: type[models.Model]) -> models.Expression:
    """A boolean column for list queries: whether the actor may `permission` each row. One query for a page,
    the same rule as scope_filter (so a list can show or hide per-row actions without a query per row)."""
    scopes = actor.scopes(permission)
    if "A" in scopes:
        return models.Value(True)
    q = scope_filter(actor, permission, model)
    if q == models.Q(pk__in=[]):
        return models.Value(False)
    return models.ExpressionWrapper(q, output_field=models.BooleanField())


def require(actor: Actor, permission: str, resource: models.Model | None = None) -> None:
    if not can(actor, permission, resource):
        # Out-of-scope records are reported as not found (existence is not disclosed; API_SPECIFICATION §3).
        raise Problem("not_found" if resource is not None else "policy.forbidden")


# visible_fields ----------------------------------------------------------------------------------------------------

_FIELD_CLASSES: dict[str, dict[str, str]] = {}


def register_field_classes(resource_type: str, field_classes: dict[str, str]) -> None:
    """Declare which fields of a resource carry a sensitive class (COMP, PERS, HLTH, PERF, COST)."""
    _FIELD_CLASSES[resource_type] = dict(field_classes)


def visible_fields(actor: Actor, resource_type: str, fields: Iterable[str]) -> list[str]:
    """Fields the actor may receive. Masked fields are omitted, not nulled (API_SPECIFICATION §3)."""
    classes = _FIELD_CLASSES.get(resource_type, {})
    return [f for f in fields if f not in classes or classes[f] in actor.classes]


# sod_check ---------------------------------------------------------------------------------------------------------


def sod_violation(rule: str, detail: str) -> Problem:
    return Problem("policy.sod_violation", detail, extra={"rule": rule})


def sod_check_not_self(actor: Actor, subject_membership_id: uuid.UUID, rule: str = "SOD-1") -> None:
    if actor.membership_id == subject_membership_id:
        raise sod_violation(rule, "You cannot approve or change your own access.")


# authentication state ----------------------------------------------------------------------------------------------


def last_authenticated_at(request: HttpRequest) -> float | None:
    from allauth.account.internal.flows.login import get_authentication_records

    records = get_authentication_records(request, request.user)
    times = [float(r["at"]) for r in records if "at" in r]
    return max(times) if times else None


def step_up_problem() -> Problem:
    return Problem("auth.step_up_required", extra={"reauthenticate_within_seconds": STEP_UP_SECONDS})


def require_step_up(request: HttpRequest) -> None:
    """N-23: privileged actions need an authentication (login or re-authentication) in the last 5 minutes."""
    at = last_authenticated_at(request)
    if at is None or time.time() - at > STEP_UP_SECONDS:
        raise step_up_problem()


def current_actor(request: HttpRequest) -> Actor:
    if not request.user.is_authenticated:
        raise Problem("auth.unauthenticated")
    actor: Actor | None = getattr(request, "actor", None)
    if actor is None:
        raise Problem("auth.no_organization")
    if actor.requires_mfa and not actor.mfa_enabled:
        raise Problem("auth.mfa_required")
    return actor


# endpoint decorators -----------------------------------------------------------------------------------------------

F = Callable[..., Any]
POLICY_ATTR = "__ns_policy__"
PORTAL = "portal"  # the plan feature behind every client-portal route (FR-TEN-03)


@dataclass(frozen=True)
class EndpointPolicy:
    kind: str  # "permission" | "member" | "client" | "identity" | "public"
    permission: str | None = None
    step_up: bool = False
    alternatives: tuple[str, ...] = ()  # any one of permission + alternatives admits the caller
    clients: bool = False  # "member": client users too
    feature: str | None = None  # a feature of the plan the operation needs (FR-TEN-03); the portal's for clients

    @property
    def permissions(self) -> tuple[str, ...]:
        return (self.permission, *self.alternatives) if self.permission else ()


def _mark(func: F, policy: EndpointPolicy) -> F:
    setattr(func, POLICY_ATTR, policy)
    return func


def permission(perm: str, *alternatives: str, step_up: bool = False, feature: str | None = None) -> Callable[[F], F]:
    """The operation needs a bound membership holding `perm`, or one of `alternatives` (any scope); the handler
    narrows with scope_filter. Alternatives serve operations shared by two capabilities, such as the structure of
    sales units (`sales.structure`) and of the whole organization (`people.structure`)."""
    from .catalogue import CAPABILITIES

    for p in (perm, *alternatives):
        capability, _, action = p.partition(":")
        if capability not in CAPABILITIES or action not in (*CAPABILITIES[capability].actions, "read", "portal"):
            raise ValueError(f"unknown permission {p!r}")

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
            actor = current_actor(request)
            if not any(actor.scopes(p) for p in (perm, *alternatives)):
                raise Problem("policy.forbidden")
            if feature:
                entitlements.require(feature)
            if step_up:
                require_step_up(request)
            return func(request, *args, **kwargs)

        return _mark(wrapper, EndpointPolicy("permission", perm, step_up, tuple(alternatives), feature=feature))

    return decorator


def member(*, step_up: bool = False, clients: bool = False) -> Callable[[F], F]:
    """Any bound, active membership; the service applies the remaining rules (for example SOD-9 on leaving). Client
    users use the portal instead (SOD-8), unless `clients` lets them in."""

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
            actor = current_actor(request)
            if actor.member_type == "client" and not clients:
                raise Problem("policy.forbidden")
            if step_up:
                require_step_up(request)
            return func(request, *args, **kwargs)

        return _mark(wrapper, EndpointPolicy("member", None, step_up, clients=clients))

    return decorator


def client(capability: str) -> Callable[[F], F]:
    """The client portal (SOD-8): only a client membership whose role opens `capability` in the portal."""
    from .catalogue import CAPABILITIES

    if capability not in CAPABILITIES:
        raise ValueError(f"unknown capability {capability!r}")
    perm = f"{capability}:portal"

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
            actor = current_actor(request)
            if actor.member_type != "client" or not actor.scopes(perm):
                raise Problem("policy.forbidden")
            entitlements.require(PORTAL)
            return func(request, *args, **kwargs)

        return _mark(wrapper, EndpointPolicy("client", perm, feature=PORTAL))

    return decorator


def identity() -> Callable[[F], F]:
    """A signed-in identity; no organization needed (choosing or creating one, accepting an invitation)."""

    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> Any:
            if not request.user.is_authenticated:
                raise Problem("auth.unauthenticated")
            return func(request, *args, **kwargs)

        return _mark(wrapper, EndpointPolicy("identity"))

    return decorator


def public() -> Callable[[F], F]:
    def decorator(func: F) -> F:
        return _mark(func, EndpointPolicy("public"))

    return decorator
