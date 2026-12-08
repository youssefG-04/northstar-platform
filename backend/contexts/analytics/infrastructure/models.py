"""Read models for analytics (S1.10, ADR-0017, ADR-0041).

They are rebuilt from the source records (time, invoices, credit notes, expenses, leave, bookings, agreements), so they
hold no fact of their own: a rebuild from scratch gives the same rows. They keep ids, not foreign keys, so a rebuild
never locks the source tables. Money is in EGP minor units; amounts that cannot be converted are counted, so a figure
built on them shows as unavailable (N-17).
"""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.models import TenantModel


class ProjectMonth(TenantModel):
    """A project's month: time, its standard cost, fees billed on the project's lines, direct costs, media."""

    project_id = models.UUIDField()
    month = models.DateField()  # the first day
    company_id = models.UUIDField(null=True, blank=True)
    agreement_id = models.UUIDField(null=True, blank=True)
    logged_minutes = models.BigIntegerField(default=0)  # in submitted and approved weeks
    billable_minutes = models.BigIntegerField(default=0)  # of those, billable
    approved_minutes = models.BigIntegerField(default=0)
    uncosted_minutes = models.BigIntegerField(default=0)  # approved, with no standard cost for the job role that day
    cost_minor = models.BigIntegerField(default=0)  # approved time at standard cost
    fee_minor = models.BigIntegerField(default=0)  # fees on the project's invoice lines, before tax, less credit notes
    fee_unconverted = models.PositiveIntegerField(default=0)  # lines with no rate to EGP
    expense_minor = models.BigIntegerField(default=0)  # approved expenses the client does not pay back
    expense_unconverted = models.PositiveIntegerField(default=0)
    media_minor = models.BigIntegerField(default=0)  # client media budgets of campaigns starting this month (L-16)
    media_unconverted = models.PositiveIntegerField(default=0)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "project_id", "month"], name="analytics_projectmonth_uniq"),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "month"], name="analytics_projectmonth_month"),
            models.Index(fields=["organization", "company_id", "month"], name="analytics_projectmonth_company"),
        ]


class AgreementMonth(TenantModel):
    """Fees billed to an agreement on lines of no project (retainer fees, schedule items) in a month. They belong to
    a project only when the agreement funds exactly one (L-15)."""

    agreement_id = models.UUIDField()
    month = models.DateField()
    company_id = models.UUIDField()
    projects = models.PositiveIntegerField(default=0)  # how many projects the agreement funds
    fee_minor = models.BigIntegerField(default=0)
    fee_unconverted = models.PositiveIntegerField(default=0)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "agreement_id", "month"], name="analytics_agreementmonth_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "month"], name="analytics_agreementmonth_month"),
        ]


class PersonWeek(TenantModel):
    """A person's week: capacity after leave and holidays, time reported, work booked (FR-ANA-03)."""

    membership_id = models.UUIDField()
    week_start = models.DateField()
    unit_id = models.UUIDField(null=True, blank=True)  # the person's home unit when rebuilt
    capacity_minutes = models.BigIntegerField(default=0)
    leave_minutes = models.BigIntegerField(default=0)
    logged_minutes = models.BigIntegerField(default=0)
    billable_minutes = models.BigIntegerField(default=0)
    booked_minutes = models.BigIntegerField(default=0)  # confirmed bookings

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "membership_id", "week_start"], name="analytics_personweek_uniq"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "week_start"], name="analytics_personweek_week"),
        ]


BURN_KINDS = ("project", "retainer")


class Burn(TenantModel):
    """How much of a project's budget, or of a retainer period's allowance, is used; the highest threshold already
    announced, so each is announced once (FR-ANA-02)."""

    kind = models.CharField(max_length=8, choices=[(k, k) for k in BURN_KINDS])
    subject_id = models.UUIDField()  # the project or the agreement
    period_start = models.DateField(null=True, blank=True)  # retainers: the period
    period_end = models.DateField(null=True, blank=True)
    company_id = models.UUIDField(null=True, blank=True)
    budget_minutes = models.BigIntegerField(default=0)
    used_minutes = models.BigIntegerField(default=0)
    notified_bp = models.PositiveIntegerField(default=0)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "kind", "subject_id", "period_start"],
                name="analytics_burn_uniq",
                nulls_distinct=False,
            ),
        ]


class Refresh(TenantModel):
    """When the tenant's read models were last rebuilt, and what the last reconciliation found."""

    refreshed_at = models.DateTimeField(default=clock.now)
    reconciled_at = models.DateTimeField(null=True, blank=True)
    drift = models.JSONField(default=dict, blank=True)  # read model vs sources, when they differed

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization"], name="analytics_refresh_one_per_tenant"),
        ]
