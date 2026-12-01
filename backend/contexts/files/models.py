"""Files (ADR-0009). The object lives in S3 under org/<organization_id>/<context>/<id>; the original name exists only
here. A file is unusable until the scan job marks it available."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class File(TenantModel):
    class Status(models.TextChoices):
        AWAITING_UPLOAD = "awaiting_upload"
        SCANNING = "scanning"
        AVAILABLE = "available"
        QUARANTINED = "quarantined"  # malware found
        REJECTED = "rejected"  # policy: type, size, structure

    context = models.SlugField(max_length=60)
    original_name = models.CharField(max_length=255)
    extension = models.CharField(max_length=10)
    declared_type = models.CharField(max_length=100)
    detected_type = models.CharField(max_length=100, blank=True, default="")
    max_bytes = models.PositiveBigIntegerField()
    size_bytes = models.PositiveBigIntegerField(null=True, blank=True)
    sha256 = models.CharField(max_length=64, blank=True, default="")
    storage_key = models.CharField(max_length=300)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.AWAITING_UPLOAD)
    reason = models.CharField(max_length=60, blank=True, default="")
    uploaded_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    scanned_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["storage_key"], name="files_file_storage_key_uniq"),
        ]

    def __str__(self) -> str:
        return f"{self.original_name} ({self.status})"
