"""Legal entities, tax codes with dated rates, and numbering sequences."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class LegalEntity(TenantModel):
    """A company of the agency group that signs proposals and agreements and issues invoices."""

    name_en = models.CharField(max_length=200, blank=True, default="")
    name_ar = models.CharField(max_length=200, blank=True, default="")
    country = models.CharField(max_length=2)  # ISO 3166-1 alpha-2
    base_currency = models.CharField(max_length=3)
    tax_registration = models.CharField(max_length=40, blank=True, default="")
    address = models.TextField(blank=True, default="")
    prefix = models.CharField(max_length=10)  # document numbers: "<prefix>-PR-2027-0001"
    is_default = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="finance_entity_has_a_name"),
            models.UniqueConstraint(fields=["organization", "prefix"], name="finance_entity_prefix_uniq"),
            models.UniqueConstraint(
                fields=["organization"], condition=models.Q(is_default=True), name="finance_entity_one_default"
            ),
        ]


class TaxCode(TenantModel):
    legal_entity = TenantForeignKey(LegalEntity, related_name="tax_codes")
    code = models.CharField(max_length=20)  # e.g. "VAT14", or the e-invoice type code
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "legal_entity", "code"], name="finance_taxcode_uniq"),
        ]


class TaxRate(TenantModel):
    tax_code = TenantForeignKey(TaxCode, on_delete=models.CASCADE, related_name="rates")
    rate_bp = models.PositiveIntegerField()
    valid_from = models.DateField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "tax_code", "valid_from"], name="finance_taxrate_uniq"),
            models.CheckConstraint(condition=models.Q(rate_bp__lte=10_000), name="finance_taxrate_range"),
        ]


class NumberSequence(TenantModel):
    """Next number per legal entity, series and year; locked FOR UPDATE while a number is taken (no gaps)."""

    legal_entity = TenantForeignKey(LegalEntity, related_name="+")
    series = models.CharField(max_length=10)
    year = models.PositiveSmallIntegerField()
    next_value = models.PositiveIntegerField(default=1)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "legal_entity", "series", "year"], name="finance_sequence_uniq"
            ),
        ]
