from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.models import TenantModel

from ..domain.plans import DEFAULT_PLAN, FEATURES, PLANS, STATUSES


class Subscription(TenantModel):
    """The organization's plan, set by hand by the platform operator in R1 (`manage.py set_plan`). Absent: the
    default plan, active."""

    plan = models.CharField(max_length=20, choices=[(k, k) for k in PLANS], default=DEFAULT_PLAN)
    status = models.CharField(max_length=10, choices=[(s, s) for s in STATUSES], default="active")
    seats = models.PositiveIntegerField(null=True, blank=True)  # empty: the plan's
    storage_gb = models.PositiveIntegerField(null=True, blank=True)  # empty: the plan's
    without = models.JSONField(default=list, blank=True)  # features of the plan left out, from FEATURES
    ends_on = models.DateField(null=True, blank=True)  # the end of the trial or of the agreed term
    note = models.CharField(max_length=200, blank=True, default="")
    changed_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="subscription_one"),
        ]

    def __str__(self) -> str:
        return f"{self.plan} ({self.status}); without {', '.join(self.without) or 'nothing'} of {FEATURES}"
