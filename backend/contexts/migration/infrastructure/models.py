from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.models import TenantModel


class LegacyImport(TenantModel):
    """The record of an organization's import from the legacy platform (FR-MIG-01): what was read, who signed off
    the review queue, what was loaded and kept aside, the reconciliation before and after loading, and the review
    items still open. One per organization: an import always creates a new one."""

    tenant_slug = models.CharField(max_length=120)
    migration_date = models.DateField()
    source_sha256 = models.CharField(max_length=64)
    manifest_sha256 = models.CharField(max_length=64)
    signed_off_by = models.CharField(max_length=300)
    imported_at = models.DateTimeField(default=clock.now)
    counts = models.JSONField(default=dict)  # loaded records by kind
    held = models.JSONField(default=dict)  # records kept aside by entity
    reconciliation = models.JSONField(default=list)  # [{item, before, after, status}]
    review = models.JSONField(default=list)  # the interchange's review queue and the importer's own items

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="migration_import_one"),
        ]

    def __str__(self) -> str:
        return f"legacy import {self.tenant_slug}"


class ExternalId(TenantModel):
    """Which legacy row each imported record came from (MIGRATION_STRATEGY §3, `external_ids`)."""

    source = models.CharField(max_length=40, default="legacy_northstar")
    legacy_table = models.CharField(max_length=80)
    legacy_id = models.CharField(max_length=120)
    entity = models.CharField(max_length=80)
    record_id = models.UUIDField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [*TenantModel.Meta.constraints]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "legacy_table", "legacy_id"], name="migration_extid_legacy"),
            models.Index(fields=["organization", "record_id"], name="migration_extid_record"),
        ]

    def __str__(self) -> str:
        return f"{self.legacy_table}:{self.legacy_id} -> {self.entity}"


class HeldRecord(TenantModel):
    """A legacy record kept aside, as it was: an archived legacy table's row (read-only history), or an entity
    Northstar has nowhere for yet. Restricted ones (payroll, cases, attendance, HR history, performance, personal
    and health data) are stored encrypted with the field keys (kernel.fieldcrypt)."""

    entity = models.CharField(max_length=80)  # "crm.companies", or "archive:payroll" for an archived table
    record_id = models.UUIDField(null=True, blank=True)
    legacy_table = models.CharField(max_length=80, blank=True, default="")
    legacy_id = models.CharField(max_length=120, blank=True, default="")
    restricted = models.BooleanField(default=False)
    payload = models.TextField()  # the record as JSON, or its ciphertext when restricted

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [*TenantModel.Meta.constraints]
        indexes: ClassVar[list[Any]] = [models.Index(fields=["organization", "entity"], name="migration_held_entity")]

    def __str__(self) -> str:
        return f"held {self.entity} {self.record_id or self.legacy_id}"
