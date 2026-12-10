"""Tenancy application services (DoD-1: commands go through services; DoD-7: audited and published)."""

import uuid

from kernel import audit, outbox
from kernel.ids import uuid7
from kernel.tenancy import tenant_context

from .models import Organization


def create_organization(
    name: str, *, actor_id: uuid.UUID | None = None, organization_id: uuid.UUID | None = None
) -> Organization:
    """Create a tenant. Its row passes the WITH CHECK policy because the context is set to the new id first.
    The legacy importer passes the organization's id from the interchange (deterministic, MIGRATION_STRATEGY §1)."""
    organization_id = organization_id or uuid7()
    with tenant_context(organization_id):
        organization = Organization(id=organization_id, name=name)
        organization.save(force_insert=True)
        audit.record("organization.created", "organization", organization_id, {"name": name}, actor_id=actor_id)
        outbox.emit("tenancy.organization_created", {"organization_id": str(organization_id)})
    return organization


def exists(organization_id: uuid.UUID) -> bool:
    """Whether a tenant with this id exists (the legacy importer only ever creates a new one)."""
    with tenant_context(organization_id):
        return Organization.objects.filter(id=organization_id).exists()
