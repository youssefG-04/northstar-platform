"""The member directory: the identity module's query interface for other modules (BACKEND_ARCHITECTURE §2:
other modules never import another module's models). Returns plain values, scoped by row-level security."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from kernel import clock

from .models import Invitation, Membership, MembershipRole

if TYPE_CHECKING:
    from .policy import Actor


@dataclass(frozen=True)
class MemberRef:
    id: uuid.UUID
    name: str
    email: str


def members(ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, MemberRef]:
    """Display names for memberships of the current organization, in one query."""
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = Membership.objects.filter(id__in=wanted).values_list("id", "identity__name", "identity__email")
    return {mid: MemberRef(mid, name or email, email) for mid, name, email in rows}


def clients(ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """The given memberships that are client users."""
    return set(Membership.objects.filter(id__in=set(ids), type=Membership.Type.CLIENT).values_list("id", flat=True))


def active_staff(ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    """The given memberships that are active staff (the only members who can own company records)."""
    wanted = set(ids)
    if not wanted:
        return set()
    return set(
        Membership.objects.filter(
            id__in=wanted, status=Membership.Status.ACTIVE, type=Membership.Type.STAFF
        ).values_list("id", flat=True)
    )


def active_staff_by_email(emails: Iterable[str]) -> dict[str, uuid.UUID]:
    """Active staff memberships by (lower-case) e-mail, for imports that name owners by e-mail."""
    wanted = {e.strip().lower() for e in emails if e.strip()}
    if not wanted:
        return {}
    rows = Membership.objects.filter(
        identity__email__in=wanted, status=Membership.Status.ACTIVE, type=Membership.Type.STAFF
    ).values_list("identity__email", "id")
    return {email: mid for email, mid in rows}


def all_active_staff() -> set[uuid.UUID]:
    return set(
        Membership.objects.filter(status=Membership.Status.ACTIVE, type=Membership.Type.STAFF).values_list(
            "id", flat=True
        )
    )


def active_workers() -> set[uuid.UUID]:
    """Everyone who does work here: active staff and contractors (never client users)."""
    return set(
        Membership.objects.filter(
            status=Membership.Status.ACTIVE, type__in=(Membership.Type.STAFF, Membership.Type.CONTRACTOR)
        ).values_list("id", flat=True)
    )


def holders_of_role(role_key: str) -> set[uuid.UUID]:
    """Active staff holding a role template (approval chains name roles, e.g. "role:hr_manager")."""
    return set(
        MembershipRole.objects.filter(
            template__key=role_key, membership__status=Membership.Status.ACTIVE,
            membership__type=Membership.Type.STAFF,
        ).values_list("membership_id", flat=True)
    )  # fmt: skip


def holders_of_permission(permission: str, ids: Iterable[uuid.UUID] | None = None) -> set[uuid.UUID]:
    """Active staff whose roles grant a permission at any scope, optionally among the given memberships (a project's
    manager must be able to manage projects)."""
    from .models import RoleTemplateGrant

    templates = RoleTemplateGrant.objects.filter(permission=permission).values("template_id")
    rows = MembershipRole.objects.filter(
        template_id__in=templates, membership__status=Membership.Status.ACTIVE, membership__type=Membership.Type.STAFF
    )
    if ids is not None:
        rows = rows.filter(membership_id__in=set(ids))
    return set(rows.values_list("membership_id", flat=True))


def seats_taken() -> int:
    """Seats in use (FR-TEN-03): active staff and contractors, and their invitations still open. Client users are
    free."""
    workers = (Membership.Type.STAFF, Membership.Type.CONTRACTOR)
    active = Membership.objects.filter(status=Membership.Status.ACTIVE, type__in=workers).count()
    open_invitations = Invitation.objects.filter(
        member_type__in=workers, accepted_at__isnull=True, expires_at__gt=clock.now()
    ).count()
    return active + open_invitations


@dataclass(frozen=True)
class Person:
    membership_id: uuid.UUID
    identity_id: uuid.UUID
    name: str
    email: str
    locale: str
    member_type: str
    status: str


def people() -> list[Person]:
    """Everyone with a membership in the current organization, with the identity it belongs to (the export)."""
    rows = Membership.objects.order_by("id").values_list(
        "id", "identity_id", "identity__name", "identity__email", "identity__locale", "type", "status"
    )
    return [Person(*row) for row in rows]


def anyone_invited() -> bool:
    """The onboarding wizard (S-02): someone besides the first Owner was invited or works here."""
    staff = Membership.objects.filter(type__in=(Membership.Type.STAFF, Membership.Type.CONTRACTOR)).count()
    return staff > 1 or Invitation.objects.exclude(member_type=Membership.Type.CLIENT).exists()


def actor_for(membership_id: uuid.UUID) -> "Actor | None":
    """The access of a membership that is still active, for work done later on its behalf (a background job acting as
    the person who asked): the same Actor a request of theirs would get now, or None when they could no longer sign
    in (removed, suspended, or a support access that has ended)."""
    from .policy import load_actor

    membership = Membership.objects.filter(id=membership_id).first()
    if membership is None or membership.status != Membership.Status.ACTIVE:
        return None
    if membership.type == Membership.Type.SUPPORT:
        from . import support

        if support.current(membership.id) is None:
            return None
    return load_actor(membership)
