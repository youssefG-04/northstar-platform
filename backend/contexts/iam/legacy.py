"""People from the legacy platform (FR-MIG-01; ADR-0051): identities, memberships, roles and extra data classes,
loaded as they were into a new organization. The importer (contexts.migration) calls it inside the organization's
tenant context and audits what it loads.

No password is carried over (ENTITY_AND_FIELD_MAPPING §1): a new identity has no usable password and an unverified
address, so each person sets a password through "Forgot password" and enrols MFA when their role needs it. Someone
who already has a Northstar identity keeps it, with their own password.
"""

import uuid
from dataclasses import dataclass

from allauth.account.models import EmailAddress

from .models import Identity, Membership, MembershipClassGrant, MembershipRole
from .services import seed_role_templates


@dataclass(frozen=True)
class Person:
    membership_id: uuid.UUID
    email: str
    name: str
    left: bool  # an ended employee: the membership is kept, closed
    roles: tuple[str, ...]  # role template keys
    classes: tuple[str, ...]  # sensitive classes beyond what the roles hold


@dataclass(frozen=True)
class Loaded:
    memberships: int
    identities_created: int
    identities_reused: int
    class_grants: int


def load(people: list[Person]) -> Loaded:
    templates = seed_role_templates()
    unknown = sorted({r for p in people for r in p.roles} - set(templates))
    if unknown:
        raise ValueError(f"unknown role templates: {unknown}")
    created = reused = grants = 0
    for person in people:
        email = person.email.strip().lower()
        identity = Identity.objects.filter(email=email).first()
        if identity is None:
            identity = Identity.objects.create_user(email, None, name=person.name[:200])
            EmailAddress.objects.create(user=identity, email=email, verified=False, primary=True)
            created += 1
        else:
            reused += 1
        status = Membership.Status.LEFT if person.left else Membership.Status.ACTIVE
        membership = Membership(id=person.membership_id, identity=identity, type=Membership.Type.STAFF, status=status)
        membership.save(force_insert=True)
        held: set[str] = set()
        for key in dict.fromkeys(person.roles):
            MembershipRole(membership=membership, template=templates[key]).save(force_insert=True)
            held.update(templates[key].classes)
        for data_class in sorted(set(person.classes) - held):
            MembershipClassGrant(membership=membership, data_class=data_class).save(force_insert=True)
            grants += 1
    return Loaded(len(people), created, reused, grants)


def staff_memberships() -> int:
    """For the post-load reconciliation: every login of the legacy platform is a staff membership."""
    return Membership.objects.filter(type=Membership.Type.STAFF).count()
