"""Who uses the portal for which client. A client user belongs to exactly one client: the one of the last invitation
they accepted."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import QuerySet

from contexts.crm.application import companies as crm
from contexts.iam import clients, directory
from contexts.iam.policy import Actor
from kernel import audit, clock
from kernel.problems import Problem

from ..infrastructure.models import PortalUser

MANAGE = "portal.approvals:manage"


@dataclass(frozen=True)
class PortalUserView:
    id: uuid.UUID
    email: str
    name: str
    status: Literal["active", "invited", "expired"]
    created_at: datetime


def company_of(actor: Actor) -> uuid.UUID:
    row = _accepted().filter(invitation__membership_id=actor.membership_id).first()
    if row is None:
        raise Problem("not_found")
    found: uuid.UUID = row.company_id
    return found


def _accepted() -> QuerySet[PortalUser]:
    return PortalUser.objects.filter(invitation__membership__status="active").order_by("-invitation__accepted_at")


def members(company: uuid.UUID | str) -> list[uuid.UUID]:
    """The client's active portal users."""
    company_id = uuid.UUID(str(company))
    rows = _accepted().values_list("invitation__membership_id", "company_id")
    latest: dict[uuid.UUID, uuid.UUID] = {}
    for membership_id, company in rows.filter(
        invitation__membership_id__in=_accepted().filter(company_id=company_id).order_by()
        .values("invitation__membership_id")
    ):  # fmt: skip
        latest.setdefault(membership_id, company)
    return [m for m, company in latest.items() if company == company_id]


def _check(actor: Actor, company_id: uuid.UUID) -> None:
    if not crm.in_scope(actor, MANAGE, company_id):
        raise Problem("not_found")


def list_users(actor: Actor, company_id: uuid.UUID) -> list[PortalUserView]:
    _check(actor, company_id)
    rows = PortalUser.objects.filter(company_id=company_id).select_related("invitation__membership__identity")
    active, out = set(members(company_id)), []
    for r in rows.order_by("-created_at"):
        i = r.invitation
        if i.membership_id in active:
            active.discard(i.membership_id)
            out.append(PortalUserView(r.id, i.membership.identity.email, i.membership.identity.name, "active",
                                      r.created_at))  # fmt: skip
        elif i.accepted_at is None:
            waiting = i.expires_at > clock.now()
            out.append(PortalUserView(r.id, i.email, "", "invited" if waiting else "expired", r.created_at))
    return out


@transaction.atomic
def invite(actor: Actor, company_id: uuid.UUID, email: str) -> list[PortalUserView]:
    _check(actor, company_id)
    try:
        validate_email(email.strip())
    except ValidationError:
        raise Problem("validation.invalid", errors=[{"field": "email", "code": "invalid_email"}]) from None
    # a new invitation replaces those to the same address that were never accepted
    PortalUser.objects.filter(company_id=company_id, invitation__email=email.strip().lower(),
                              invitation__accepted_at__isnull=True).delete()  # fmt: skip
    row = PortalUser(company_id=company_id, invitation_id=clients.invite(actor, email))
    row.save(force_insert=True)
    audit.record("portal.user.invited", "company", company_id, {}, actor_id=actor.identity_id)
    return list_users(actor, company_id)


@transaction.atomic
def remove(actor: Actor, company_id: uuid.UUID, user_id: uuid.UUID) -> list[PortalUserView]:
    _check(actor, company_id)
    row = PortalUser.objects.select_for_update().filter(company_id=company_id, id=user_id).first()
    if row is None:
        raise Problem("not_found")
    clients.remove(actor, row.invitation_id)
    row.delete()
    audit.record("portal.user.removed", "company", company_id, {}, actor_id=actor.identity_id)
    return list_users(actor, company_id)


def signer(actor: Actor) -> str:
    """The name recorded with a client's decision."""
    return directory.members([actor.membership_id])[actor.membership_id].name
