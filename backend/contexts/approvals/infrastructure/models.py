"""The approvals engine (S1.2): versioned chains per request type, requests bound to an exact subject version, and
their sequential steps. A step can never be decided by the requester: checked by the engine and by the database."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

REQUEST_STATUSES = ("pending", "approved", "rejected", "returned", "cancelled")
STEP_STATUSES = ("waiting", "pending", "approved", "rejected", "returned", "skipped", "cancelled")


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


class ApprovalPolicy(TenantModel):
    """The chain for one request type from a date. A chain in force is never edited: a new one starts later."""

    request_type = models.CharField(max_length=40)
    valid_from = models.DateTimeField()
    steps = models.JSONField()  # [{"rules": [...], "when": [...], "sla_hours": n}]
    fallback = models.CharField(max_length=80, default="role:owner")  # when a step resolves to nobody
    created_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "request_type", "valid_from"], name="approvals_policy_uniq"
            ),
        ]


class ApprovalRequest(TenantModel):
    request_type = models.CharField(max_length=40)
    subject_id = models.UUIDField()
    subject_version = models.PositiveIntegerField()  # the decision is bound to this version of the subject
    summary = models.CharField(max_length=300)  # what the approver sees in the inbox (English)
    summary_ar = models.CharField(max_length=300, blank=True, default="")  # the same in Arabic
    attributes = models.JSONField(default=dict)  # what conditions read (days, discount, amount...)
    requester = TenantForeignKey("iam.Membership", related_name="+")
    excluded = models.JSONField(default=list)  # membership ids that may not decide (authors, creators)
    policy = TenantForeignKey(ApprovalPolicy, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=10, choices=_choices(REQUEST_STATUSES), default="pending")
    current_step = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(default=clock.now)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            # One open request per subject version: resubmitting a new version cancels the earlier one first.
            models.UniqueConstraint(
                fields=["organization", "request_type", "subject_id"], condition=models.Q(status="pending"),
                name="approvals_one_pending_per_subject",
            ),
            models.CheckConstraint(condition=models.Q(status__in=REQUEST_STATUSES), name="approvals_request_status"),
        ]  # fmt: skip
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "request_type", "subject_id"], name="approvals_subject_idx"),
        ]


class ApprovalStep(TenantModel):
    request = TenantForeignKey(ApprovalRequest, on_delete=models.CASCADE, related_name="steps")
    position = models.PositiveSmallIntegerField()
    rule = models.CharField(max_length=80)  # the rule that resolved the approvers (or a permission rule, live)
    approvers = models.JSONField(default=list)  # membership ids resolved when the step became pending
    requester = TenantForeignKey("iam.Membership", related_name="+")  # denormalized for the SOD-1 backstop
    status = models.CharField(max_length=10, choices=_choices(STEP_STATUSES), default="waiting")
    due_at = models.DateTimeField(null=True, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)
    decided_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    comment = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "request", "position"], name="approvals_step_uniq"),
            # SOD-1 database backstop: nobody decides a step of their own request.
            models.CheckConstraint(
                condition=models.Q(decided_by__isnull=True) | ~models.Q(decided_by=models.F("requester")),
                name="approvals_no_self_decision",
            ),
            models.CheckConstraint(condition=models.Q(status__in=STEP_STATUSES), name="approvals_step_status"),
        ]
