from django.db import models

from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class Widget(TenantModel):
    name = models.CharField(max_length=200)
    owner_membership_id = models.UUIDField(null=True, blank=True)  # scope "O" (own records)

    def __str__(self) -> str:
        return self.name


class Gadget(TenantModel):
    widget = TenantForeignKey(Widget, related_name="gadgets")
    label = models.CharField(max_length=200)

    def __str__(self) -> str:
        return self.label
