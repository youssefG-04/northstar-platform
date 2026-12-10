"""Break-glass support access (FR-IAM-06, SOD-7; ADR-0049).

A Northstar operator (an identity marked `is_operator`) asks for access to one organization, with a reason and at most
72 hours (`manage.py request_support_access`). The Owners are told. An Owner approves it, signed in within the last
minutes (step-up), or declines it. While it lasts the operator holds a support membership: fixed read-only grants
(catalogue.SUPPORT_GRANTS), MFA required, every write refused and every read that returns data recorded in the
organization's audit log (session.ActorMiddleware). An Owner can revoke it at any time; at its end the membership is
closed and the next request is refused.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db.models import Count
from django.http import HttpRequest

from kernel import audit, clock, outbox
from kernel.models import AuditEvent
from kernel.problems import Problem

from . import directory
from .models import Identity, Membership, SupportAccess
from .policy import Actor

log = logging.getLogger("northstar.security")
MAX_HOURS = 72
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# Writes a support session may still make: choosing another organization and the person's own language.
ALLOWED_WRITES = frozenset({("POST", "/api/v1/session/organization"), ("PUT", "/api/v1/me/locale")})
READ = "support.read"
SHOWN = 20
READS_SHOWN = 200
Status = SupportAccess.Status


@dataclass(frozen=True)
class AccessView:
    id: uuid.UUID
    operator_name: str
    operator_email: str
    reason: str
    hours: int
    status: str
    requested_at: datetime
    decided_at: datetime | None
    starts_at: datetime | None
    ends_at: datetime | None
    closed_at: datetime | None
    reads: int


@dataclass(frozen=True)
class Read:
    at: datetime
    method: str
    path: str


# the operator's side -------------------------------------------------------------------------------------------------


def request(operator_email: str, reason: str, hours: int) -> SupportAccess:
    """Run in the organization's tenant context by the platform operator's command."""
    operator = Identity.objects.filter(email=operator_email.strip().lower(), is_operator=True, is_active=True).first()
    if operator is None:
        raise Problem("validation.invalid", errors=[{"field": "operator", "code": "support.not_an_operator"}])
    reason = reason.strip()
    if not 10 <= len(reason) <= 500:
        raise Problem("validation.invalid", errors=[{"field": "reason", "code": "support.reason_length"}])
    if not 1 <= hours <= MAX_HOURS:
        raise Problem("validation.invalid", errors=[{"field": "hours", "code": "support.too_long"}])
    member = Membership.objects.filter(identity=operator).exclude(type=Membership.Type.SUPPORT).exists()
    if member:  # an operator who also works for the organization uses that membership, never break-glass
        raise Problem("conflict.duplicate", "This operator is a member of the organization.")
    if SupportAccess.objects.filter(operator=operator, status__in=(Status.REQUESTED, Status.ACTIVE)).exists():
        raise Problem("conflict.duplicate", "This operator already has an open request or access.")
    access = SupportAccess(operator=operator, reason=reason, hours=hours)
    access.save(force_insert=True)
    audit.record("support_access.requested", "support_access", access.id, {"hours": hours}, actor_id=operator.id)
    outbox.emit(
        "iam.support_access_requested",
        {
            "access_id": str(access.id),
            "operator": operator.name or operator.email,
            "reason": reason,
            "hours": hours,
            "notify_membership_ids": sorted(str(m) for m in directory.holders_of_role("owner")),
        },
    )
    return access


# the Owner's side ----------------------------------------------------------------------------------------------------


def accesses() -> list[AccessView]:
    return _views(list(SupportAccess.objects.select_related("operator").order_by("-requested_at")[:SHOWN]))


def view(access_id: uuid.UUID) -> AccessView:
    rows = list(SupportAccess.objects.select_related("operator").filter(id=access_id))
    if not rows:
        raise Problem("not_found")
    return _views(rows)[0]


def _views(rows: list[SupportAccess]) -> list[AccessView]:
    counts = dict(
        AuditEvent.objects.filter(action=READ, target_type="support_access", target_id__in=[str(a.id) for a in rows])
        .values("target_id")
        .annotate(n=Count("id"))
        .values_list("target_id", "n")
    )  # fmt: skip
    return [
        AccessView(
            a.id,
            a.operator.name or a.operator.email,
            a.operator.email,
            a.reason,
            a.hours,
            a.status,
            a.requested_at,
            a.decided_at,
            a.starts_at,
            a.ends_at,
            a.closed_at,
            int(counts.get(str(a.id), 0)),
        )
        for a in rows
    ]


def reads(access_id: uuid.UUID) -> list[Read]:
    if not SupportAccess.objects.filter(id=access_id).exists():
        raise Problem("not_found")
    events = AuditEvent.objects.filter(action=READ, target_type="support_access", target_id=str(access_id))
    return [
        Read(e.occurred_at, str(e.changes.get("method", "")), str(e.changes.get("path", "")))
        for e in events.order_by("-occurred_at")[:READS_SHOWN]
    ]


def _open(access_id: uuid.UUID) -> SupportAccess:
    access = SupportAccess.objects.select_for_update().filter(id=access_id).first()
    if access is None:
        raise Problem("not_found")
    return access


def approve(actor: Actor, access_id: uuid.UUID) -> SupportAccess:
    """Step-up is checked by the endpoint. The access starts now and lasts the hours asked for."""
    access = _open(access_id)
    if access.status != Status.REQUESTED:
        raise Problem("state.invalid_transition", "This request was already decided.")
    membership = Membership.objects.select_for_update().filter(identity_id=access.operator_id).first()
    if membership is None:
        membership = Membership(identity_id=access.operator_id, type=Membership.Type.SUPPORT)
        membership.save(force_insert=True)
    elif membership.type != Membership.Type.SUPPORT:
        raise Problem("conflict.duplicate", "This operator is a member of the organization.")
    else:  # a support membership from an earlier access opens again; sessions bound to its old version stay ended
        membership.status = Membership.Status.ACTIVE
        membership.authz_version += 1
        membership.save(update_fields=["status", "authz_version"])
    now = clock.now()
    access.status, access.decided_by_id, access.decided_at = Status.ACTIVE, actor.membership_id, now
    access.starts_at, access.ends_at, access.membership = now, now + timedelta(hours=access.hours), membership
    access.save(update_fields=["status", "decided_by", "decided_at", "starts_at", "ends_at", "membership"])
    audit.record(
        "support_access.approved", "support_access", access.id, {"ends_at": access.ends_at.isoformat()},
        actor_id=actor.identity_id,
    )  # fmt: skip
    return access


def revoke(actor: Actor, access_id: uuid.UUID) -> SupportAccess:
    """A request is declined; an access in progress ends at once."""
    access = _open(access_id)
    if access.status == Status.REQUESTED:
        access.status, access.decided_by_id, access.decided_at = Status.DECLINED, actor.membership_id, clock.now()
        access.save(update_fields=["status", "decided_by", "decided_at"])
        audit.record("support_access.declined", "support_access", access.id, {}, actor_id=actor.identity_id)
        return access
    if access.status != Status.ACTIVE:
        raise Problem("state.invalid_transition", "This access has already ended.")
    _close(access, Status.REVOKED, actor.membership_id)
    audit.record("support_access.revoked", "support_access", access.id, {}, actor_id=actor.identity_id)
    return access


def _close(access: SupportAccess, status: str, by: uuid.UUID | None) -> None:
    access.status, access.closed_by_id, access.closed_at = status, by, clock.now()
    access.save(update_fields=["status", "closed_by", "closed_at"])
    if access.membership_id is not None:
        membership = Membership.objects.select_for_update().get(id=access.membership_id)
        membership.status = Membership.Status.LEFT
        membership.authz_version += 1  # every session bound to it ends on its next request
        membership.save(update_fields=["status", "authz_version"])


def end_due(day: date) -> int:
    """Daily: close the accesses whose time is over (requests are refused from that moment by current())."""
    del day
    due = list(SupportAccess.objects.select_for_update().filter(status=Status.ACTIVE, ends_at__lte=clock.now()))
    for access in due:
        _close(access, Status.ENDED, None)
        audit.record("support_access.ended", "support_access", access.id, {})
    return len(due)


# every request of a support session (session.ActorMiddleware) --------------------------------------------------------


def current(membership_id: uuid.UUID) -> SupportAccess | None:
    """The access a support membership holds now; None once it ended, was revoked or its time is over."""
    return (
        SupportAccess.objects.filter(membership_id=membership_id, status=Status.ACTIVE, ends_at__gt=clock.now())
        .order_by("-starts_at")
        .first()
    )  # fmt: skip


def may_write(request: HttpRequest) -> bool:
    return request.method in SAFE_METHODS or (request.method, request.path) in ALLOWED_WRITES


def refused_write(access: SupportAccess, request: HttpRequest) -> None:
    """The request's transaction rolls back with the refusal, so the security log keeps it."""
    log.warning("support write refused: access=%s %s %s", access.id, request.method, request.path)


def record_read(access: SupportAccess, request: HttpRequest) -> None:
    if request.method not in SAFE_METHODS:
        return
    audit.record(
        READ, "support_access", access.id, {"method": request.method, "path": request.get_full_path()[:500]},
        actor_id=access.operator_id,
    )  # fmt: skip
