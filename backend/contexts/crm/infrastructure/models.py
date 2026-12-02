"""Companies and contacts (DOMAIN_MODEL §3.4; DATABASE_ARCHITECTURE §3).

Duplicate keys are enforced by partial unique indexes per tenant, so two concurrent requests cannot both create
the same company or contact; the application checks first only to name the existing record in its answer.
"""

from typing import Any, ClassVar

from django.contrib.postgres.indexes import GinIndex
from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.records import CHANNELS, LIFECYCLES


def _unique_when_set(model: str, column: str) -> models.UniqueConstraint:
    return models.UniqueConstraint(
        fields=["organization", column],
        condition=~models.Q(**{column: ""}),
        name=f"crm_{model}_{column}_uniq",
    )


class Company(TenantModel):
    name_en = models.CharField(max_length=200, blank=True, default="")
    name_ar = models.CharField(max_length=200, blank=True, default="")
    lifecycle = models.CharField(max_length=12, choices=[(v, v.title()) for v in LIFECYCLES], default="prospect")
    industry = models.CharField(max_length=100, blank=True, default="")
    website = models.CharField(max_length=255, blank=True, default="")
    email = models.CharField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    tax_id = models.CharField(max_length=40, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    owner = TenantForeignKey("iam.Membership", related_name="+")
    account_manager = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    # The owner's home unit when the owner was assigned (ADR-0029). Hierarchical scopes filter on it; it changes only
    # by reassignment or by an explicit move of the owner with "records follow". NULL = unassigned.
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")
    # Derived by the domain layer (normalize.py); never written by clients.
    domain = models.CharField(max_length=255, blank=True, default="")
    name_en_key = models.CharField(max_length=200, blank=True, default="")
    name_ar_key = models.CharField(max_length=200, blank=True, default="")
    search_text = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="crm_company_has_a_name"),
            models.CheckConstraint(condition=models.Q(lifecycle__in=LIFECYCLES), name="crm_company_lifecycle_valid"),
            _unique_when_set("company", "name_en_key"),
            _unique_when_set("company", "name_ar_key"),
            _unique_when_set("company", "domain"),
            _unique_when_set("company", "tax_id"),
        ]
        indexes: ClassVar[list[Any]] = [
            # Owner and account-manager lookups use the (organization_id, column) indexes from composite_fk.
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="crm_company_search_trgm"),
        ]


class Contact(TenantModel):
    company = TenantForeignKey(Company, related_name="contacts")
    name = models.CharField(max_length=200)
    job_title = models.CharField(max_length=120, blank=True, default="")
    email = models.CharField(max_length=254, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    phone_key = models.CharField(max_length=20, blank=True, default="")
    preferred_channel = models.CharField(
        max_length=12, choices=[(v, v.title()) for v in CHANNELS], blank=True, default=""
    )
    notes = models.TextField(blank=True, default="")
    search_text = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name=""), name="crm_contact_has_a_name"),
            _unique_when_set("contact", "email"),
            _unique_when_set("contact", "phone_key"),
        ]
        indexes: ClassVar[list[Any]] = [
            GinIndex(fields=["search_text"], opclasses=["gin_trgm_ops"], name="crm_contact_search_trgm"),
            models.Index(fields=["organization", "company", "id"], name="crm_contact_company_idx"),
        ]
