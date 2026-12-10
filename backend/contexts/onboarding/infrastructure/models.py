from typing import Any, ClassVar

from django.db import models

from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class Onboarding(TenantModel):
    """The organization's progress through the onboarding wizard (S-02). One row per organization, made on first use."""

    marks = models.JSONField(default=dict, blank=True)  # step -> "done" | "skipped", as the person marked it
    pack = models.CharField(max_length=20, blank=True, default="")
    pack_applied_at = models.DateTimeField(null=True, blank=True)
    pack_applied_by = TenantForeignKey("iam.Membership", null=True, related_name="+")
    created = models.JSONField(default=dict, blank=True)  # what the pack added: skills, positions, services...
    finished_at = models.DateTimeField(null=True, blank=True)
    finished_by = TenantForeignKey("iam.Membership", null=True, related_name="+")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="onboarding_one"),
        ]

    def __str__(self) -> str:
        return f"onboarding {self.id}"
