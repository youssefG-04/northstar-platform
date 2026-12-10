from typing import Any, ClassVar

from django.db import models

from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.rules import KEYS


class Switch(TenantModel):
    """An automation turned off or on again. With no row an automation is on: they are built in (FR-AUT-01)."""

    key = models.CharField(max_length=40, choices=[(k, k) for k in KEYS])
    enabled = models.BooleanField(default=True)
    changed_by = TenantForeignKey("iam.Membership", related_name="+")
    changed_at = models.DateTimeField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "key"], name="automations_switch_one"),
        ]

    def __str__(self) -> str:
        return f"{self.key}: {'on' if self.enabled else 'off'}"
