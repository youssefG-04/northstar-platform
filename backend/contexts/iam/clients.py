"""Client users: the identity module's interface for the client portal (SOD-8). Inviting and removing them needs only
the right to work with that client, which the portal checks; they can never hold a staff role."""

import uuid

from django.db.models import F

from kernel import audit, clock
from kernel.problems import Problem

from . import services
from .models import Invitation, Membership
from .policy import Actor

ROLE = "client_user"


def invite(actor: Actor, email: str) -> uuid.UUID:
    """The invitation's id; earlier unused ones to the same address stop working."""
    address = email.strip().lower()
    taken = Membership.objects.filter(identity__email=address).exclude(status=Membership.Status.LEFT)
    if taken.exists():
        raise Problem("validation.invalid", errors=[{"field": "email", "code": "already_a_member"}])
    Invitation.objects.filter(email=address, accepted_at__isnull=True).update(expires_at=clock.now())
    invitation, _ = services.invite(actor, address, [ROLE], Membership.Type.CLIENT)
    return invitation.id


def remove(actor: Actor, invitation_id: uuid.UUID) -> None:
    """End one client user's access at once, or cancel an invitation not yet accepted."""
    invitation = Invitation.objects.select_for_update().get(id=invitation_id)
    if invitation.membership_id is None:
        Invitation.objects.filter(id=invitation.id).update(expires_at=clock.now())
    else:
        Membership.objects.filter(id=invitation.membership_id, type=Membership.Type.CLIENT).update(
            status=Membership.Status.LEFT, authz_version=F("authz_version") + 1
        )  # their sessions end on the next request
    audit.record("iam.client_user.removed", "invitation", invitation.id, {}, actor_id=actor.identity_id)
