from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.export import STATUSES


class Export(TenantModel):
    """One export of the organization's records and files (FR-TEN-05): asked for by the Owner, built by a worker,
    kept KEEP_DAYS, then deleted from storage. The row stays, as the record that it happened."""

    status = models.CharField(max_length=10, choices=[(s, s) for s in STATUSES], default="queued")
    requested_by = TenantForeignKey("iam.Membership", related_name="+")
    requested_at = models.DateTimeField(default=clock.now)
    finished_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    storage_key = models.CharField(max_length=300, blank=True, default="")
    filename = models.CharField(max_length=120, blank=True, default="")
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    counts = models.JSONField(default=dict, blank=True)  # tables, rows, files, missing files
    error = models.CharField(max_length=200, blank=True, default="")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [*TenantModel.Meta.constraints]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "-requested_at"], name="lifecycle_export_recent")
        ]

    def __str__(self) -> str:
        return f"export {self.id}: {self.status}"
