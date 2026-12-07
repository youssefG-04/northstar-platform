"""Client portal (S1.9). Client users are memberships; a row here ties each one to exactly one client (SOD-8)."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class PortalBrand(TenantModel):
    """The agency's logo and accent colour on its clients' portal."""

    logo = TenantForeignKey("files.File", null=True, blank=True, related_name="+")
    accent = models.CharField(max_length=7, blank=True, default="")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="portal_one_brand"),
        ]


class PortalUser(TenantModel):
    """Someone at a client, invited to its portal. The invitation carries their membership once they accept it."""

    company = TenantForeignKey("crm.Company", related_name="+")
    invitation = TenantForeignKey("iam.Invitation", related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "invitation"], name="portal_one_client"),
        ]
