"""What the agency sets up for its clients' portal: its branding, and each client's people (FR-POR-01)."""

import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Literal

from django.http import HttpRequest
from ninja import Field, Router, Schema
from ninja.responses import Status

from contexts.iam import policy

from ..application import access, brand

router = Router(tags=["portal"])


class PortalBrandOut(Schema):
    logo_id: uuid.UUID | None
    accent: str
    accent_light: str
    accent_dark: str


class PortalBrandIn(Schema):
    logo_id: uuid.UUID | None = None
    accent: str = Field("", max_length=7)


class PortalUserOut(Schema):
    id: uuid.UUID
    email: str
    name: str
    status: Literal["active", "invited", "expired"]
    created_at: datetime


class PortalInviteIn(Schema):
    email: str = Field(max_length=254)


def _users(rows: list[access.PortalUserView]) -> list[PortalUserOut]:
    return [PortalUserOut.model_validate(asdict(r)) for r in rows]


@router.get("/portal-brand", response=PortalBrandOut)
@policy.permission(brand.SETTINGS, feature="portal")
def get_brand(request: HttpRequest) -> PortalBrandOut:
    return PortalBrandOut.model_validate(asdict(brand.get()))


@router.put("/portal-brand", response=PortalBrandOut)
@policy.permission(brand.SETTINGS, feature="portal")
def put_brand(request: HttpRequest, payload: PortalBrandIn) -> PortalBrandOut:
    """The accent is adjusted until it is readable in both themes."""
    view = brand.save(policy.current_actor(request), logo_id=payload.logo_id, colour=payload.accent)
    return PortalBrandOut.model_validate(asdict(view))


@router.get("/companies/{company_id}/portal-users", response=list[PortalUserOut])
@policy.permission(access.MANAGE, feature="portal")
def list_portal_users(request: HttpRequest, company_id: uuid.UUID) -> list[PortalUserOut]:
    return _users(access.list_users(policy.current_actor(request), company_id))


@router.post("/companies/{company_id}/portal-users", response={201: list[PortalUserOut]})
@policy.permission(access.MANAGE, feature="portal")
def invite_portal_user(
    request: HttpRequest, company_id: uuid.UUID, payload: PortalInviteIn
) -> Status[list[PortalUserOut]]:
    """SOD-8: they will see only this client."""
    return Status(201, _users(access.invite(policy.current_actor(request), company_id, payload.email)))


@router.delete("/companies/{company_id}/portal-users/{user_id}", response=list[PortalUserOut])
@policy.permission(access.MANAGE)
def remove_portal_user(request: HttpRequest, company_id: uuid.UUID, user_id: uuid.UUID) -> list[PortalUserOut]:
    """Ends their access at once."""
    return _users(access.remove(policy.current_actor(request), company_id, user_id))
