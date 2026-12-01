from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class Notification(TenantModel):
    """In-app notification (BACKEND_ARCHITECTURE §9). Text is not stored: `kind` + `params` are rendered in the
    reader's language by the client, so a notification reads correctly after a language switch."""

    recipient = TenantForeignKey("iam.Membership", related_name="+")
    kind = models.CharField(max_length=80)
    params = models.JSONField(default=dict)
    link = models.CharField(max_length=300, blank=True, default="")
    event_id = models.UUIDField()
    created_at = models.DateTimeField(default=clock.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "recipient", "event_id", "kind"], name="notifications_once"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.kind} -> {self.recipient_id}"
