"""Expenses (S1.7c, FR-FIN-08)."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

STATUSES = ("draft", "submitted", "approved", "rejected")
CATEGORIES = ("travel", "accommodation", "meals", "production", "software", "printing", "other")


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


class Expense(TenantModel):
    membership = TenantForeignKey("iam.Membership", related_name="+")
    project = TenantForeignKey("delivery.Project", null=True, blank=True, related_name="+")
    category = models.CharField(max_length=14, choices=_choices(CATEGORIES))
    description = models.CharField(max_length=300)
    spent_on = models.DateField()
    currency = models.CharField(max_length=3)
    amount_minor = models.BigIntegerField()  # as paid
    rebill = models.BooleanField(default=False)  # the project's client pays it back
    receipt = TenantForeignKey("files.File", null=True, blank=True, related_name="+")
    no_receipt_reason = models.CharField(max_length=300, blank=True, default="")
    status = models.CharField(max_length=10, choices=_choices(STATUSES), default="draft")
    decided_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_comment = models.TextField(blank=True, default="")
    billed_ref = models.UUIDField(null=True, blank=True)  # the invoice line that billed it (N-10)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(amount_minor__gt=0), name="expenses_expense_positive"),
            models.CheckConstraint(
                condition=models.Q(rebill=False) | models.Q(project__isnull=False), name="expenses_expense_rebill"
            ),
            # SOD-1: nobody decides their own expense, whatever the application does.
            models.CheckConstraint(
                condition=models.Q(decided_by__isnull=True) | ~models.Q(decided_by=models.F("membership")),
                name="expenses_expense_sod1",
            ),
            models.CheckConstraint(
                condition=models.Q(billed_ref__isnull=True) | models.Q(status="approved", rebill=True),
                name="expenses_expense_billed",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "membership", "-spent_on"], name="expenses_person_idx"),
        ]
