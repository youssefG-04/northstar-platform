"""Tenancy application services (DoD-1: commands go through services; DoD-7: audited and published)."""

import uuid

from kernel import audit, outbox
from kernel.ids import uuid7
from kernel.tenancy import tenant_context

from .models import Organization


def create_organization(name: str, *, actor_id: uuid.UUID | None = None) -> Organization:
    """Create a tenant. Its row passes the WITH CHECK policy because the context is set to the new id first."""
    organization_id = uuid7()
    with tenant_context(organization_id):
        organization = Organization(id=organization_id, name=name)
        organization.save(force_insert=True)
        audit.record("organization.created", "organization", organization_id, {"name": name}, actor_id=actor_id)
        outbox.emit("tenancy.organization_created", {"organization_id": str(organization_id)})
    return organization
