"""Identity-and-access API (API_SPECIFICATION §5 "Me / session", "Memberships")."""

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Any, Literal

from django.db.models import Prefetch, QuerySet
from django.http import HttpRequest
from ninja import Field, Router, Schema, Status

from kernel import entitlements
from kernel.pagination import DEFAULT_LIMIT, InvalidCursor, keyset_page
from kernel.problems import Problem
from kernel.tenancy import tenant_context

from . import policy, services, session, support
from .catalogue import ROLES
from .models import Identity, Membership, MembershipRole, PrivilegedGrantRequest, RoleTemplate

router = Router(tags=["identity and access"])


def _identity(request: HttpRequest) -> Identity:
    user = request.user
    assert isinstance(user, Identity)
    return user


def _stepped_up(request: HttpRequest) -> bool:
    try:
        policy.require_step_up(request)
    except Problem:
        return False
    return True


# schemas -------------------------------------------------------------------------------------------------------------


class IdentityOut(Schema):
    id: uuid.UUID
    email: str
    name: str
    locale: str
    mfa_enabled: bool


class MembershipBrief(Schema):
    id: uuid.UUID
    type: str
    roles: list[str]
    classes: list[str]


class OrganizationBrief(Schema):
    id: uuid.UUID
    name: str


class LocaleIn(Schema):
    locale: Literal["en", "ar"]


class MeOut(Schema):
    identity: IdentityOut
    organization: OrganizationBrief | None
    membership: MembershipBrief | None
    capabilities: dict[str, list[str]]
    mfa_required: bool
    # the features of the plan this organization has (FR-TEN-03); screens hide the rest
    features: list[str] = Field(default_factory=list)
    # a support session (SOD-7): when its read-only access ends
    support_ends_at: datetime | None = None


class OrganizationChoice(Schema):
    organization_id: uuid.UUID
    organization_name: str
    membership_id: uuid.UUID
    status: str


class OrganizationIn(Schema):
    name: str


class BindIn(Schema):
    organization_id: uuid.UUID


class MembershipOut(Schema):
    id: uuid.UUID
    identity_id: uuid.UUID
    email: str
    type: str
    status: str
    roles: list[str]


class MembershipPage(Schema):
    items: list[MembershipOut]
    next_cursor: str | None


class InvitationIn(Schema):
    email: str
    roles: list[str]
    member_type: Literal["staff", "contractor", "client"] = "staff"


class InvitationOut(Schema):
    id: uuid.UUID
    expires_at: str


class TokenIn(Schema):
    token: str


class RoleIn(Schema):
    role: str


class ClassIn(Schema):
    data_class: str


class GrantOut(Schema):
    status: str
    request_id: uuid.UUID | None = None


class PrivilegedGrantOut(Schema):
    id: uuid.UUID
    membership_id: uuid.UUID
    role: str
    requested_by: uuid.UUID
    status: str


class TransferIn(Schema):
    membership_id: uuid.UUID


class RoleTemplateOut(Schema):
    key: str
    name_en: str
    name_ar: str
    member_type: str
    privileged: bool
    classes: list[str]


# me and session ------------------------------------------------------------------------------------------------------


def _me(request: HttpRequest) -> MeOut:
    from allauth.mfa.utils import is_mfa_enabled

    identity = _identity(request)
    actor: policy.Actor | None = getattr(request, "actor", None)
    identity_out = IdentityOut(
        id=identity.id,
        email=identity.email,
        name=identity.name,
        locale=identity.locale,
        mfa_enabled=is_mfa_enabled(identity),
    )
    if actor is None:
        return MeOut(identity=identity_out, organization=None, membership=None, capabilities={}, mfa_required=False)
    from contexts.tenancy.models import Organization

    organization = Organization.objects.get(id=actor.organization_id)
    return MeOut(
        identity=identity_out,
        organization=OrganizationBrief(id=organization.id, name=organization.name),
        membership=MembershipBrief(
            id=actor.membership_id, type=actor.member_type, roles=sorted(actor.roles), classes=sorted(actor.classes)
        ),
        capabilities={p: sorted(s) for p, s in sorted(actor.grants.items())},
        mfa_required=actor.requires_mfa and not actor.mfa_enabled,
        features=entitlements.features(),
        support_ends_at=_support_ends_at(actor),
    )


def _support_ends_at(actor: policy.Actor) -> datetime | None:
    if actor.member_type != Membership.Type.SUPPORT:
        return None
    access = support.current(actor.membership_id)
    return access.ends_at if access else None


@router.get("/me", response=MeOut)
@policy.identity()
def me(request: HttpRequest) -> MeOut:
    """Identity, bound organization and effective capabilities. Allowed before MFA enrolment so the UI can prompt."""
    return _me(request)


@router.put("/me/locale", response=MeOut)
@policy.identity()
def set_locale(request: HttpRequest, payload: LocaleIn) -> MeOut:
    """The language of one's messages (and of the client portal)."""
    identity = _identity(request)
    identity.locale = payload.locale
    identity.save(update_fields=["locale"])
    return _me(request)


@router.get("/organizations", response=list[OrganizationChoice])
@policy.identity()
def my_organizations(request: HttpRequest) -> list[OrganizationChoice]:
    return [
        OrganizationChoice(
            organization_id=m.organization_id,
            organization_name=m.organization_name,
            membership_id=m.membership_id,
            status=m.status,
        )
        for m in services.identity_memberships(_identity(request).pk)
        if m.status == "active"
    ]


@router.post("/organizations", response={201: OrganizationBrief})
@policy.identity()
def create_organization(request: HttpRequest, payload: OrganizationIn) -> Status[OrganizationBrief]:
    name = payload.name.strip()
    if not 1 <= len(name) <= 200:
        raise Problem("validation.invalid", errors=[{"field": "name", "code": "length"}])
    organization, membership = services.bootstrap_organization(name, _identity(request))
    session.bind(request, membership.id, organization.id, membership.authz_version)
    return Status(201, OrganizationBrief(id=organization.id, name=organization.name))


@router.post("/session/organization", response=OrganizationBrief)
@policy.identity()
def bind_organization(request: HttpRequest, payload: BindIn) -> OrganizationBrief:
    """Switch the session to another organization the identity belongs to (MULTI_TENANCY_DESIGN §2)."""
    match = [
        m
        for m in services.identity_memberships(_identity(request).pk)
        if m.organization_id == payload.organization_id and m.status == "active"
    ]
    if not match:
        raise Problem("not_found")
    session.bind(request, match[0].membership_id, match[0].organization_id, match[0].authz_version)
    return OrganizationBrief(id=match[0].organization_id, name=match[0].organization_name)


@router.post("/session/leave-organization", response={204: None})
@policy.member(clients=True)
def leave_organization(request: HttpRequest) -> Status[None]:
    services.leave(policy.current_actor(request))
    session.unbind(request)
    return Status(204, None)


# memberships ---------------------------------------------------------------------------------------------------------


def _membership_out(m: Membership) -> MembershipOut:
    return MembershipOut(
        id=m.id,
        identity_id=m.identity_id,
        email=m.identity.email,
        type=m.type,
        status=m.status,
        roles=sorted(r.template.key for r in m.roles.all()),
    )


def _memberships() -> QuerySet[Membership]:
    return Membership.objects.select_related("identity").prefetch_related(
        Prefetch("roles", queryset=MembershipRole.objects.select_related("template"))
    )


@router.get("/memberships", response=MembershipPage)
@policy.permission("iam.users:read")
def list_memberships(request: HttpRequest, cursor: str | None = None, limit: int = DEFAULT_LIMIT) -> MembershipPage:
    actor = policy.current_actor(request)
    queryset = _memberships().filter(policy.scope_filter(actor, "iam.users:read", Membership))
    try:
        page = keyset_page(queryset, cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return MembershipPage(items=[_membership_out(m) for m in page.items], next_cursor=page.next_cursor)


@router.get("/memberships/{membership_id}", response=MembershipOut)
@policy.permission("iam.users:read")
def get_membership(request: HttpRequest, membership_id: uuid.UUID) -> MembershipOut:
    actor = policy.current_actor(request)
    membership = (
        _memberships().filter(policy.scope_filter(actor, "iam.users:read", Membership), id=membership_id).first()
    )
    if membership is None:
        raise Problem("not_found")
    return _membership_out(membership)


@router.post("/memberships/{membership_id}/roles", response={200: GrantOut, 202: GrantOut})
@policy.permission("iam.users:manage")
def grant_role(request: HttpRequest, membership_id: uuid.UUID, payload: RoleIn) -> Status[GrantOut]:
    result = services.grant_role(
        policy.current_actor(request), membership_id, payload.role, stepped_up=_stepped_up(request)
    )
    return Status(202 if result.status == "pending_confirmation" else 200, GrantOut(**result.__dict__))


@router.delete("/memberships/{membership_id}/roles/{role}", response={204: None})
@policy.permission("iam.users:manage")
def revoke_role(request: HttpRequest, membership_id: uuid.UUID, role: str) -> Status[None]:
    if role not in ROLES:
        raise Problem("not_found")
    services.revoke_role(policy.current_actor(request), membership_id, role, stepped_up=_stepped_up(request))
    return Status(204, None)


@router.post("/memberships/{membership_id}/classes", response={204: None})
@policy.permission("iam.users:manage", step_up=True)
def grant_class(request: HttpRequest, membership_id: uuid.UUID, payload: ClassIn) -> Status[None]:
    services.grant_class(policy.current_actor(request), membership_id, payload.data_class)
    return Status(204, None)


@router.post("/memberships/{membership_id}/suspend", response={204: None})
@policy.permission("iam.users:manage")
def suspend_membership(request: HttpRequest, membership_id: uuid.UUID) -> Status[None]:
    services.set_status(
        policy.current_actor(request), membership_id, Membership.Status.SUSPENDED, stepped_up=_stepped_up(request)
    )
    return Status(204, None)


@router.post("/memberships/{membership_id}/reactivate", response={204: None})
@policy.permission("iam.users:manage")
def reactivate_membership(request: HttpRequest, membership_id: uuid.UUID) -> Status[None]:
    services.set_status(
        policy.current_actor(request), membership_id, Membership.Status.ACTIVE, stepped_up=_stepped_up(request)
    )
    return Status(204, None)


@router.get("/role-templates", response=list[RoleTemplateOut])
@policy.permission("iam.users:read")
def list_role_templates(request: HttpRequest) -> list[RoleTemplateOut]:
    return [
        RoleTemplateOut(
            key=t.key,
            name_en=t.name_en,
            name_ar=t.name_ar,
            member_type=t.member_type,
            privileged=t.privileged,
            classes=list(t.classes),
        )
        for t in RoleTemplate.objects.order_by("key")
    ]


# invitations ---------------------------------------------------------------------------------------------------------


@router.post("/invitations", response={201: InvitationOut})
@policy.permission("iam.users:manage")
def create_invitation(request: HttpRequest, payload: InvitationIn) -> Status[InvitationOut]:
    invitation, _token = services.invite(
        policy.current_actor(request), payload.email, payload.roles, payload.member_type
    )
    return Status(201, InvitationOut(id=invitation.id, expires_at=invitation.expires_at.isoformat()))


@router.post("/invitations/accept", response=OrganizationBrief)
@policy.identity()
def accept_invitation(request: HttpRequest, payload: TokenIn) -> OrganizationBrief:
    membership = services.accept_invitation(_identity(request), payload.token)
    with tenant_context(membership.organization_id):
        version = Membership.objects.values_list("authz_version", flat=True).get(id=membership.id)
        from contexts.tenancy.models import Organization

        organization = Organization.objects.get(id=membership.organization_id)
    session.bind(request, membership.id, membership.organization_id, version)
    return OrganizationBrief(id=organization.id, name=organization.name)


class ClaimIn(Schema):
    token: str
    name: str = Field(max_length=200)
    password: str = Field(max_length=200)


@router.post("/invitations/claim", response=OrganizationBrief, auth=None)
@policy.public()
def claim_invitation(request: HttpRequest, payload: ClaimIn) -> OrganizationBrief:
    """A client user's first visit: the e-mailed invitation proves their address; they choose a name and a password
    and are signed in."""
    from django.contrib.auth import login
    from django.middleware.csrf import CsrfViewMiddleware

    if CsrfViewMiddleware(lambda r: None).process_view(request, None, (), {}) is not None:  # type: ignore[arg-type]
        raise Problem("auth.csrf_failed")
    identity = services.claim_invitation(payload.token, name=payload.name, password=payload.password)
    login(request, identity, backend="allauth.account.auth_backends.AuthenticationBackend")
    organization = OrganizationBrief.model_validate({"id": request.session[session.ORGANIZATION], "name": ""})
    with tenant_context(organization.id):
        from contexts.tenancy.models import Organization

        organization.name = Organization.objects.get(id=organization.id).name
    return organization


# privileged grants and ownership (SOD-2, SOD-9) -----------------------------------------------------------------


@router.get("/privileged-grants", response=list[PrivilegedGrantOut])
@policy.permission("iam.privileged_grants:read")
def list_privileged_grants(request: HttpRequest) -> list[PrivilegedGrantOut]:
    return [
        PrivilegedGrantOut(
            id=r.id, membership_id=r.membership_id, role=r.template.key, requested_by=r.requested_by_id, status=r.status
        )
        for r in PrivilegedGrantRequest.objects.select_related("template")
        .filter(status="pending")
        .order_by("-id")[:200]
    ]


@router.post("/privileged-grants/{request_id}/confirm", response={204: None})
@policy.permission("iam.privileged_grants:manage", step_up=True)
def confirm_privileged_grant(request: HttpRequest, request_id: uuid.UUID) -> Status[None]:
    services.decide_privileged_grant(policy.current_actor(request), request_id, confirm=True, stepped_up=True)
    return Status(204, None)


@router.post("/privileged-grants/{request_id}/reject", response={204: None})
@policy.permission("iam.privileged_grants:manage")
def reject_privileged_grant(request: HttpRequest, request_id: uuid.UUID) -> Status[None]:
    services.decide_privileged_grant(policy.current_actor(request), request_id, confirm=False, stepped_up=False)
    return Status(204, None)


@router.post("/ownership/transfer", response={204: None})
@policy.permission("iam.privileged_grants:manage", step_up=True)
def transfer_ownership(request: HttpRequest, payload: TransferIn) -> Status[None]:
    services.transfer_ownership(policy.current_actor(request), payload.membership_id, stepped_up=True)
    return Status(204, None)


# break-glass support access (FR-IAM-06, SOD-7) -----------------------------------------------------------------------


class SupportAccessOut(Schema):
    id: uuid.UUID
    operator_name: str
    operator_email: str
    reason: str
    hours: int
    status: Literal["requested", "declined", "active", "revoked", "ended"]
    requested_at: datetime
    decided_at: datetime | None
    starts_at: datetime | None
    ends_at: datetime | None
    closed_at: datetime | None
    reads: int


class SupportReadOut(Schema):
    at: datetime
    method: str
    path: str


@router.get("/support-access-requests", response=list[SupportAccessOut])
@policy.permission("iam.privileged_grants:manage")
def list_support_access(request: HttpRequest) -> list[dict[str, Any]]:
    return [asdict(a) for a in support.accesses()]


@router.get("/support-access-requests/{access_id}/reads", response=list[SupportReadOut])
@policy.permission("iam.privileged_grants:manage")
def support_access_reads(request: HttpRequest, access_id: uuid.UUID) -> list[dict[str, Any]]:
    return [asdict(r) for r in support.reads(access_id)]


@router.post("/support-access-requests/{access_id}/approve", response=SupportAccessOut)
@policy.permission("iam.privileged_grants:manage", step_up=True)
def approve_support_access(request: HttpRequest, access_id: uuid.UUID) -> dict[str, Any]:
    support.approve(policy.current_actor(request), access_id)
    return asdict(support.view(access_id))


@router.post("/support-access-requests/{access_id}/revoke", response=SupportAccessOut)
@policy.permission("iam.privileged_grants:manage")
def revoke_support_access(request: HttpRequest, access_id: uuid.UUID) -> dict[str, Any]:
    support.revoke(policy.current_actor(request), access_id)
    return asdict(support.view(access_id))
