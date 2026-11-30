from django.db import models

from kernel.fields import TenantForeignKey
from kernel.models import TenantModel


class Widget(TenantModel):
    name = models.CharField(max_length=200)


class Gadget(TenantModel):
    widget = TenantForeignKey(Widget, related_name="gadgets")
    label = models.CharField(max_length=200)
