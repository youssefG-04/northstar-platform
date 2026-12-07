"""The agency's look in its clients' portal: a logo and one accent colour (FR-POR-01)."""

import uuid
from dataclasses import dataclass
from typing import Any

from contexts.files import services as files
from contexts.files.access import ContextPolicy, register
from contexts.iam.policy import Actor
from contexts.tenancy.models import Organization
from kernel import audit
from kernel.problems import Problem

from ..domain import accent
from ..infrastructure.models import PortalBrand

SETTINGS = "org.settings:manage"
LOGO_CONTEXT = "portal.logo"
LOGO_TYPES = ("image/png", "image/jpeg", "image/webp")


@dataclass(frozen=True)
class BrandView:
    logo_id: uuid.UUID | None
    accent: str
    accent_light: str
    accent_dark: str


def get() -> BrandView:
    row = PortalBrand.objects.first()
    colour = accent.parse(row.accent) if row else None
    light, dark = accent.tones(colour) if colour else ("", "")
    return BrandView(row.logo_id if row else None, row.accent if row else "", light, dark)


def save(actor: Actor, *, logo_id: uuid.UUID | None, colour: str) -> BrandView:
    if colour and accent.parse(colour) is None:
        raise Problem("validation.invalid", errors=[{"field": "accent", "code": "invalid_colour"}])
    row = PortalBrand.objects.first() or PortalBrand()
    if logo_id and logo_id != row.logo_id:
        file = files.readable(actor, logo_id)
        if file.context != LOGO_CONTEXT or file.declared_type not in LOGO_TYPES:
            raise Problem("validation.invalid", errors=[{"field": "logo_id", "code": "invalid_file"}])
    row.logo_id, row.accent = logo_id, colour.lower()
    row.save()
    audit.record("portal.brand.updated", "portal_brand", row.id, {"accent": row.accent}, actor_id=actor.identity_id)
    return get()


def agency_name(actor: Actor) -> str:
    return Organization.objects.values_list("name", flat=True).get(id=actor.organization_id)


def logo_url(actor: Actor) -> str:
    logo_id = get().logo_id
    if logo_id is None:
        raise Problem("not_found")
    return files.published_url(actor, logo_id, quiet=True)


def _may_set(actor: Actor) -> bool:
    return bool(actor.scopes(SETTINGS))


def _can_read(actor: Actor, file: Any) -> bool:
    return _may_set(actor)


register(LOGO_CONTEXT, ContextPolicy(can_upload=_may_set, can_read=_can_read))
