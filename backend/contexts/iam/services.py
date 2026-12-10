"""Identity-and-access application services (DoD-1). Every rule here has a test named after its catalogue ID.

SOD-2  only an Owner grants a privileged role; every privileged grant notifies all Owners; with two or more Owners a
       second Owner must confirm.
SOD-3  nobody grants a sensitive class, or a template containing privileged permissions, that they do not hold.
       Interpretations recorded in docs/delivery/slices/S0.4.md: (a) ordinary permissions are granted through the
       "users and ordinary roles" capability, SOD-3 guards classes and privileged permissions; (b) privileged ROLES
       are granted by an Owner under SOD-2's controls (second Owner, notification, step-up) even when they carry
       classes the Owner does not hold - otherwise HR Manager (HLTH, PERF, PERS) could never be granted. Direct
       class grants follow SOD-3 for everyone.
SOD-9  the last Owner cannot leave or be demoted; ownership transfer needs re-authentication.
N-23   privileged grants, class grants and ownership transfer need re-authentication within 5 minutes.
SOD-1  nobody changes their own access upwards (self-grant); reducing your own access is allowed except SOD-9.
"""

import base64
import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.db import IntegrityError, connection, transaction
from django.db.models import F

from contexts.tenancy.models import Organization
from contexts.tenancy.services import create_organization
from kernel import audit, clock, entitlements, outbox
from kernel.emails import send_templated
from kernel.problems import Problem
from kernel.tenancy import as_organization_id, tenant_context

from .catalogue import CLASSES, PRIVILEGED_PERMISSIONS, PRIVILEGED_ROLES, ROLES, default_templates
from .models import (
    Identity,
    Invitation,
    Membership,
    MembershipClassGrant,
    MembershipRole,
    PrivilegedGrantRequest,
    RoleTemplate,
    RoleTemplateGrant,
)
from .policy import Actor, sod_check_not_self, sod_violation, step_up_problem

INVITATION_DAYS = 7


# organizations -----------------------------------------------------------------------------------------------------


def seed_role_templates() -> dict[str, RoleTemplate]:
    """Copy the catalogue's default templates into the current tenant (USER_ROLES §3)."""
    definitions = default_templates()
    templates = RoleTemplate.objects.bulk_create(
        [
            RoleTemplate(
                key=key,
                name_en=d.role.name_en,
                name_ar=d.role.name_ar,
                member_type=d.role.member_type,
                privileged=d.role.privileged,
                classes=sorted(d.classes),
            )
            for key, d in definitions.items()
        ]
    )
    by_key = {t.key: t for t in templates}
    RoleTemplateGrant.objects.bulk_create(
        [
            RoleTemplateGrant(
                template=by_key[key], permission=g.permission, scope=g.scope, configurable=g.configurable, note=g.note
            )
            for key, d in definitions.items()
            for g in d.grants
        ]
    )
    return by_key


@transaction.atomic
def bootstrap_organization(name: str, owner: Identity) -> tuple[Organization, Membership]:
    """A new tenant, usable without vendor intervention: templates seeded, the creator is its first Owner."""
    organization = create_organization(name, actor_id=None)
    with tenant_context(organization.id):
        templates = seed_role_templates()
        membership = Membership.objects.create(identity=owner, type=Membership.Type.STAFF)
        MembershipRole.objects.create(membership=membership, template=templates["owner"])
        audit.record("membership.created", "membership", membership.id, {"roles": ["owner"]})
    return organization, membership


@dataclass(frozen=True)
class IdentityMembership:
    organization_id: uuid.UUID
    organization_name: str
    membership_id: uuid.UUID
    status: str
    type: str
    authz_version: int


def identity_memberships(identity_id: object) -> list[IdentityMembership]:
    """The identity's own memberships across tenants, through the one reviewed SECURITY DEFINER function."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT * FROM iam_identity_memberships(%s)", [str(identity_id)])
        return [IdentityMembership(*row) for row in cursor.fetchall()]


# helpers -------------------------------------------------------------------------------------------------------------


def _membership(membership_id: uuid.UUID | str) -> Membership:
    membership = Membership.objects.filter(id=membership_id).first()
    if membership is None:
        raise Problem("not_found")
    return membership


def _template(key: str) -> RoleTemplate:
    template = RoleTemplate.objects.filter(key=key).first()
    if template is None:
        raise Problem("validation.invalid", errors=[{"field": "role", "code": "role.unknown"}])
    return template


def _touch(membership: Membership) -> None:
    Membership.objects.filter(id=membership.id).update(authz_version=F("authz_version") + 1)


def _owner_ids() -> list[uuid.UUID]:
    return list(
        MembershipRole.objects.filter(template__key="owner", membership__status=Membership.Status.ACTIVE).values_list(
            "membership_id", flat=True
        )
    )


def _check_sod3(actor: Actor, template: RoleTemplate) -> None:
    missing_classes = set(template.classes) - actor.classes
    if missing_classes:
        raise sod_violation(
            "SOD-3", f"You cannot grant data classes you do not hold: {', '.join(sorted(missing_classes))}."
        )
    privileged = set(template.grants.values_list("permission", flat=True)) & PRIVILEGED_PERMISSIONS
    missing = {p for p in privileged if not actor.scopes(p)}
    if missing:
        raise sod_violation("SOD-3", f"You cannot grant permissions you do not hold: {', '.join(sorted(missing))}.")


def _require_step_up_if(needed: bool, stepped_up: bool) -> None:
    if needed and not stepped_up:
        raise step_up_problem()


def _notify_owners(event: str, payload: dict[str, Any]) -> None:
    # Owners are notified through the outbox; the notification module (S0.7) turns it into email and in-app alerts.
    outbox.emit(event, {**payload, "notify_membership_ids": [str(i) for i in _owner_ids()]})


def _apply_grant(actor: Actor, membership: Membership, template: RoleTemplate) -> None:
    try:
        with transaction.atomic():
            MembershipRole.objects.create(membership=membership, template=template, granted_by_id=actor.membership_id)
    except IntegrityError:
        raise Problem("conflict.duplicate", "The member already has this role.") from None
    _touch(membership)
    audit.record(
        "membership.role_granted", "membership", membership.id, {"role": template.key}, actor_id=actor.identity_id
    )


# roles ---------------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GrantResult:
    status: str  # "granted" | "pending_confirmation"
    request_id: uuid.UUID | None = None


def grant_role(actor: Actor, membership_id: uuid.UUID | str, role_key: str, *, stepped_up: bool) -> GrantResult:
    privileged = role_key in PRIVILEGED_ROLES
    if privileged and not actor.is_owner:  # SOD-2, decided from the request alone (no existence oracle)
        raise sod_violation("SOD-2", "Only an Organization Owner can grant this role.")
    _require_step_up_if(privileged, stepped_up)  # N-23
    membership = _membership(membership_id)
    sod_check_not_self(actor, membership.id)
    template = _template(role_key)
    if template.member_type != membership.type:
        raise Problem("validation.invalid", errors=[{"field": "role", "code": "role.member_type_mismatch"}])
    if membership.status != Membership.Status.ACTIVE:
        raise Problem("state.invalid_transition", "The membership is not active.")
    if not privileged:  # privileged roles: SOD-2 governs (see the module docstring, interpretation b)
        _check_sod3(actor, template)
    if not privileged:
        _apply_grant(actor, membership, template)
        return GrantResult("granted")
    other_owners = [o for o in _owner_ids() if o != actor.membership_id]
    if other_owners:  # SOD-2: a second Owner must confirm
        request = PrivilegedGrantRequest.objects.create(
            membership=membership, template=template, requested_by_id=actor.membership_id
        )
        audit.record(
            "privileged_grant.requested", "membership", membership.id, {"role": role_key}, actor_id=actor.identity_id
        )
        _notify_owners("iam.privileged_grant_requested", {"request_id": str(request.id), "role": role_key})
        return GrantResult("pending_confirmation", request.id)
    _apply_grant(actor, membership, template)
    _notify_owners("iam.privileged_grant_applied", {"membership_id": str(membership.id), "role": role_key})
    return GrantResult("granted")


def decide_privileged_grant(actor: Actor, request_id: uuid.UUID | str, *, confirm: bool, stepped_up: bool) -> None:
    if not actor.is_owner:
        raise sod_violation("SOD-2", "Only an Organization Owner can decide privileged grants.")
    _require_step_up_if(confirm, stepped_up)
    request = PrivilegedGrantRequest.objects.select_for_update().filter(id=request_id).first()
    if request is None:
        raise Problem("not_found")
    if request.status != PrivilegedGrantRequest.Status.PENDING:
        raise Problem("state.invalid_transition", "This request was already decided.")
    if request.requested_by_id == actor.membership_id:
        raise sod_violation("SOD-2", "A second Owner must confirm this grant.")
    sod_check_not_self(actor, request.membership_id)
    request.status = PrivilegedGrantRequest.Status.CONFIRMED if confirm else PrivilegedGrantRequest.Status.REJECTED
    request.decided_by_id = actor.membership_id
    request.decided_at = clock.now()
    request.save(update_fields=["status", "decided_by", "decided_at"])
    if confirm:
        _apply_grant(actor, request.membership, request.template)
    audit.record(
        f"privileged_grant.{request.status}", "membership", request.membership_id, {}, actor_id=actor.identity_id
    )
    _notify_owners(f"iam.privileged_grant_{request.status}", {"request_id": str(request.id)})


def revoke_role(actor: Actor, membership_id: uuid.UUID | str, role_key: str, *, stepped_up: bool) -> None:
    privileged = role_key in PRIVILEGED_ROLES
    if privileged and not actor.is_owner:
        raise sod_violation("SOD-2", "Only an Organization Owner can remove this role.")
    _require_step_up_if(privileged, stepped_up)
    membership = _membership(membership_id)
    role = MembershipRole.objects.filter(membership=membership, template__key=role_key).first()
    if role is None:
        raise Problem("not_found")
    if role_key == "owner" and _owner_ids() == [membership.id]:
        raise sod_violation("SOD-9", "The last Owner cannot be removed. Transfer ownership first.")
    role.delete()
    _touch(membership)
    audit.record("membership.role_revoked", "membership", membership.id, {"role": role_key}, actor_id=actor.identity_id)
    if privileged:
        _notify_owners("iam.privileged_role_revoked", {"membership_id": str(membership.id), "role": role_key})


def grant_class(actor: Actor, membership_id: uuid.UUID | str, data_class: str) -> None:
    if data_class not in CLASSES:
        raise Problem("validation.invalid", errors=[{"field": "data_class", "code": "data_class.unknown"}])
    if data_class not in actor.classes:  # SOD-3
        raise sod_violation("SOD-3", f"You cannot grant {data_class}, which you do not hold.")
    membership = _membership(membership_id)
    sod_check_not_self(actor, membership.id)
    try:
        with transaction.atomic():
            MembershipClassGrant.objects.create(
                membership=membership, data_class=data_class, granted_by_id=actor.membership_id
            )
    except IntegrityError:
        raise Problem("conflict.duplicate") from None
    _touch(membership)
    audit.record(
        "membership.class_granted", "membership", membership.id, {"class": data_class}, actor_id=actor.identity_id
    )


def set_status(actor: Actor, membership_id: uuid.UUID | str, status: str, *, stepped_up: bool) -> None:
    membership = _membership(membership_id)
    sod_check_not_self(actor, membership.id)
    held = set(MembershipRole.objects.filter(membership=membership).values_list("template__key", flat=True))
    if held & PRIVILEGED_ROLES:
        if not actor.is_owner:
            raise sod_violation("SOD-2", "Only an Organization Owner can change the status of a privileged member.")
        _require_step_up_if(True, stepped_up)
    if status != Membership.Status.ACTIVE and "owner" in held and _owner_ids() == [membership.id]:
        raise sod_violation("SOD-9", "The last Owner cannot be suspended.")
    reactivated = status == Membership.Status.ACTIVE and membership.status != Membership.Status.ACTIVE
    if reactivated and membership.type != Membership.Type.CLIENT:
        entitlements.require_room("seats")
    Membership.objects.filter(id=membership.id).update(status=status, authz_version=F("authz_version") + 1)
    audit.record(f"membership.{status}", "membership", membership.id, {}, actor_id=actor.identity_id)


def leave(actor: Actor) -> None:
    if actor.is_owner and _owner_ids() == [actor.membership_id]:
        raise sod_violation("SOD-9", "The last Owner cannot leave. Transfer ownership first.")
    Membership.objects.filter(id=actor.membership_id).update(
        status=Membership.Status.LEFT, authz_version=F("authz_version") + 1
    )
    audit.record("membership.left", "membership", actor.membership_id, {}, actor_id=actor.identity_id)


def transfer_ownership(actor: Actor, membership_id: uuid.UUID | str, *, stepped_up: bool) -> None:
    """SOD-9: the current Owner, re-authenticated, hands ownership to an active staff member."""
    if not actor.is_owner:
        raise sod_violation("SOD-9", "Only the current Owner can transfer ownership.")
    _require_step_up_if(True, stepped_up)
    target = _membership(membership_id)
    sod_check_not_self(actor, target.id, rule="SOD-9")
    if target.type != Membership.Type.STAFF or target.status != Membership.Status.ACTIVE:
        raise Problem("state.invalid_transition", "Ownership can only go to an active staff member.")
    if _owner_ids() != [actor.membership_id]:
        raise Problem("state.invalid_transition", "With several Owners, grant Owner and let a second Owner confirm.")
    owner = _template("owner")
    _apply_grant(actor, target, owner)
    MembershipRole.objects.filter(membership_id=actor.membership_id, template=owner).delete()
    Membership.objects.filter(id=actor.membership_id).update(authz_version=F("authz_version") + 1)
    audit.record(
        "ownership.transferred", "membership", target.id, {"from": str(actor.membership_id)}, actor_id=actor.identity_id
    )
    _notify_owners("iam.ownership_transferred", {"to_membership_id": str(target.id)})


# invitations -------------------------------------------------------------------------------------------------------


def _token_hash(secret: bytes) -> str:
    return hashlib.sha256(secret).hexdigest()


def invite(actor: Actor, email: str, role_keys: list[str], member_type: str) -> tuple[Invitation, str]:
    """Invitations carry ordinary roles only; privileged roles are granted afterwards through SOD-2."""
    if not role_keys or len(set(role_keys)) != len(role_keys):
        raise Problem("validation.invalid", errors=[{"field": "roles", "code": "roles.invalid"}])
    if set(role_keys) & PRIVILEGED_ROLES:
        raise sod_violation("SOD-2", "Privileged roles are granted after the invitation is accepted.")
    for key in role_keys:
        if key not in ROLES or ROLES[key].member_type != member_type:
            raise Problem("validation.invalid", errors=[{"field": "roles", "code": "role.member_type_mismatch"}])
        _check_sod3(actor, _template(key))
    if member_type != Membership.Type.CLIENT:
        entitlements.require_room("seats")  # an open invitation holds a seat (FR-TEN-03)
    secret = secrets.token_bytes(32)
    invitation = Invitation.objects.create(
        email=email.strip().lower(),
        member_type=member_type,
        role_keys=role_keys,
        token_hash=_token_hash(secret),
        invited_by_id=actor.membership_id,
        expires_at=clock.now() + timedelta(days=INVITATION_DAYS),
    )
    token = base64.urlsafe_b64encode(actor.organization_id.bytes + secret).rstrip(b"=").decode()
    app = settings.NS_PORTAL_URL if member_type == Membership.Type.CLIENT else settings.NS_FRONTEND_URL
    link = f"{app}/invitations/accept?token={token}"
    organization = Organization.objects.get(id=actor.organization_id)
    # The invitee's language is unknown: one message in both languages (kernel.emails), delivered by the worker.
    transaction.on_commit(
        lambda: send_templated(
            [invitation.email], "iam_invitation", {"organization": organization.name, "link": link}, "both"
        )
    )
    audit.record("invitation.created", "invitation", invitation.id, {"roles": role_keys}, actor_id=actor.identity_id)
    return invitation, token


def claim_invitation(token: str, *, name: str, password: str) -> Identity:
    """A client user's first visit (S1.9): the e-mailed link proves the address, so they only choose a name and a
    password. Someone who already has a login signs in and accepts instead (no oracle on who has one: both answers
    come only after the token is checked)."""
    from allauth.account.models import EmailAddress
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        organization_id, secret = as_organization_id(uuid.UUID(bytes=raw[:16])), raw[16:]
    except (ValueError, TypeError):
        raise Problem("not_found") from None
    with tenant_context(organization_id):
        invitation = Invitation.objects.filter(token_hash=_token_hash(secret)).first()
        if invitation is None or invitation.accepted_at is not None or invitation.expires_at < clock.now():
            raise Problem("not_found")
        if invitation.member_type != Membership.Type.CLIENT:
            raise Problem("not_found")  # staff sign up and verify their address in the staff app
        email = invitation.email
    if Identity.objects.filter(email__iexact=email).exists():
        raise Problem("conflict.duplicate", "You already have a login: sign in to accept.",
                      errors=[{"field": "email", "code": "sign_in_instead"}])  # fmt: skip
    if not name.strip():
        raise Problem("validation.invalid", errors=[{"field": "name", "code": "required"}])
    identity = Identity(email=email, name=name.strip()[:200])
    try:
        validate_password(password, identity)
    except ValidationError as exc:
        codes = [{"field": "password", "code": e.code or "invalid"} for e in exc.error_list]
        raise Problem("validation.invalid", errors=codes) from None
    identity.set_password(password)
    identity.save()
    EmailAddress.objects.create(user=identity, email=email, verified=True, primary=True)
    accept_invitation(identity, token)
    return identity


def accept_invitation(identity: Identity, token: str) -> Membership:
    from allauth.account.models import EmailAddress

    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        organization_id, secret = as_organization_id(uuid.UUID(bytes=raw[:16])), raw[16:]
    except (ValueError, TypeError):
        raise Problem("not_found") from None
    if len(secret) != 32:
        raise Problem("not_found")
    with tenant_context(organization_id):
        invitation = Invitation.objects.select_for_update().filter(token_hash=_token_hash(secret)).first()
        if invitation is None or invitation.accepted_at is not None or invitation.expires_at < clock.now():
            raise Problem("not_found")
        verified = EmailAddress.objects.filter(user=identity, email__iexact=invitation.email, verified=True).exists()
        if not verified:  # same answer as an unknown token: no oracle on who was invited
            raise Problem("not_found")
        membership = Membership.objects.filter(identity=identity).first()
        if membership is None:
            membership = Membership.objects.create(identity=identity, type=invitation.member_type)
        elif membership.status == Membership.Status.LEFT:
            Membership.objects.filter(id=membership.id).update(
                status=Membership.Status.ACTIVE, type=invitation.member_type, authz_version=F("authz_version") + 1
            )
            membership.refresh_from_db()
        else:
            raise Problem("conflict.duplicate", "You are already a member of this organization.")
        for key in invitation.role_keys:
            MembershipRole.objects.get_or_create(
                membership=membership, template=_template(key), defaults={"granted_by_id": invitation.invited_by_id}
            )
        invitation.accepted_at = clock.now()
        invitation.membership = membership
        invitation.save(update_fields=["accepted_at", "membership"])
        audit.record("invitation.accepted", "invitation", invitation.id, {}, actor_id=identity.pk)
    return membership
