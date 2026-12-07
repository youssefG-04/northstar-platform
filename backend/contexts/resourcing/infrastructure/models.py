"""Resourcing and time: weekly timesheets, time entries on tasks with a rate snapshot, running timers (S1.6a); planned
work by week (S1.6b)."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.bookings import CONFIDENCE, MAX_WEEK_MINUTES
from ..domain.rules import MAX_DAY_MINUTES, TIMESHEET_STATUSES


class Timesheet(TenantModel):
    """One person's week (it starts on the work week's first day). Approval locks its entries (N-3)."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    week_start = models.DateField()
    status = models.CharField(max_length=10, choices=[(s, s) for s in TIMESHEET_STATUSES], default="open")
    version = models.PositiveIntegerField(default=1)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    decision_comment = models.TextField(blank=True, default="")  # the reason a week was sent back
    reopen_reason = models.TextField(blank=True, default="")  # N-3: why an approved week was reopened
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership", "week_start"], name="resourcing_sheet_week"),
            models.CheckConstraint(condition=models.Q(status__in=TIMESHEET_STATUSES), name="resourcing_sheet_status"),
            # SOD-1 backstop: nobody decides their own week
            models.CheckConstraint(
                condition=models.Q(decided_by__isnull=True) | ~models.Q(decided_by=models.F("membership")),
                name="resourcing_sheet_not_self_decided",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "status", "week_start"], name="resourcing_sheet_status_idx"),
        ]


class TimeEntry(TenantModel):
    """Minutes on a task on one day, for its assignee (D-8). The rates in force that day are kept with it, so later
    price or cost changes never alter recorded time (sell: the client's rate card in the agreement's currency; cost:
    the job role's standard rate in EGP, class COST)."""

    timesheet = TenantForeignKey(Timesheet, on_delete=models.CASCADE, related_name="entries")
    membership = TenantForeignKey("iam.Membership", related_name="+")
    task = TenantForeignKey("delivery.Task", related_name="+")
    project = TenantForeignKey("delivery.Project", null=True, blank=True, related_name="+")
    date = models.DateField()
    minutes = models.PositiveIntegerField()
    billable = models.BooleanField(default=False)
    note = models.CharField(max_length=500, blank=True, default="")
    job_role = TenantForeignKey("commercial.JobRole", null=True, blank=True, related_name="+")
    sell_currency = models.CharField(max_length=3, blank=True, default="")
    sell_minor_per_hour = models.BigIntegerField(null=True, blank=True)
    cost_minor_per_hour = models.BigIntegerField(null=True, blank=True)  # EGP
    billed_ref = models.UUIDField(null=True, blank=True)  # what billed it (S1.7)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership", "task", "date"], name="resourcing_entry_day"),
            # D-8: more than zero, at most a day
            models.CheckConstraint(
                condition=models.Q(minutes__gt=0, minutes__lte=MAX_DAY_MINUTES), name="resourcing_entry_minutes"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "membership", "date"], name="resourcing_entry_person_idx"),
            models.Index(fields=["organization", "task"], name="resourcing_entry_task_idx"),
            models.Index(
                fields=["organization", "billed_ref"],
                condition=models.Q(billed_ref__isnull=False),
                name="resourcing_entry_billed_idx",
            ),
        ]


class RunningTimer(TenantModel):
    """At most one per person; stopping it adds the elapsed minutes to the task's entry for the day."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    task = TenantForeignKey("delivery.Task", related_name="+")
    started_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership"], name="resourcing_one_timer"),
        ]


class Booking(TenantModel):
    """Planned minutes in one week (S1.6b), for a person or a job role nobody fills yet; on a project, or on a deal
    (always tentative, N-11)."""

    membership = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    job_role = TenantForeignKey("commercial.JobRole", null=True, blank=True, related_name="+")
    project = TenantForeignKey("delivery.Project", null=True, blank=True, related_name="+")
    opportunity = TenantForeignKey("crm.Opportunity", null=True, blank=True, related_name="+")
    confidence = models.CharField(max_length=10, choices=[(c, c) for c in CONFIDENCE])
    week_start = models.DateField()
    minutes = models.PositiveIntegerField()
    note = models.CharField(max_length=500, blank=True, default="")
    override_reason = models.CharField(max_length=500, blank=True, default="")  # why work was planned over leave
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(membership__isnull=True) ^ models.Q(job_role__isnull=True),
                name="resourcing_booking_who",
            ),
            models.CheckConstraint(
                condition=models.Q(project__isnull=True) ^ models.Q(opportunity__isnull=True),
                name="resourcing_booking_what",
            ),
            models.CheckConstraint(condition=models.Q(confidence__in=CONFIDENCE), name="resourcing_booking_confidence"),
            # N-11: a deal is never confirmed work
            models.CheckConstraint(
                condition=models.Q(opportunity__isnull=True) | models.Q(confidence="tentative"),
                name="resourcing_booking_deal_tentative",
            ),
            models.CheckConstraint(
                condition=models.Q(minutes__gt=0, minutes__lte=MAX_WEEK_MINUTES), name="resourcing_booking_minutes"
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "week_start"], name="resourcing_booking_week_idx"),
            models.Index(fields=["organization", "membership", "week_start"], name="resourcing_booking_person_idx"),
            models.Index(fields=["organization", "project"], name="resourcing_booking_project_idx"),
        ]
