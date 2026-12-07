"""Delivery (S1.5a): templates, projects with members, budget by role, phases, milestones and risks; tasks with
dependencies and required skills; deliverable types with workflow fields, deliverables and their versions; and
campaigns (client media budgets kept apart from agency fees, L-16)."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

from ..domain.rules import (
    CAMPAIGN_STATUSES,
    CLIENT_REVIEW_STATUSES,
    DELIVERABLE_STATUSES,
    PRIORITIES,
    PROJECT_STATUSES,
    SEVERITIES,
    TASK_STATUSES,
)


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


class ProjectTemplate(TenantModel):
    """Phases with tasks (relative days, estimate, job role), milestones, linked to a catalogue service."""

    name_en = models.CharField(max_length=200, blank=True, default="")
    name_ar = models.CharField(max_length=200, blank=True, default="")
    service = TenantForeignKey("commercial.Service", null=True, blank=True, related_name="+")
    phases = models.JSONField(default=list)
    milestones = models.JSONField(default=list)  # [{"title_en", "title_ar", "offset_days"}]
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="delivery_template_has_a_name"),
        ]


class Project(TenantModel):
    number = models.CharField(max_length=40)
    name = models.CharField(max_length=200)
    company = TenantForeignKey("crm.Company", null=True, blank=True, related_name="+")  # none: internal
    agreement = TenantForeignKey("commercial.Agreement", null=True, blank=True, related_name="+")
    billable = models.BooleanField(default=True)
    manager = TenantForeignKey("iam.Membership", related_name="+")
    owning_unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")  # the manager's
    template = TenantForeignKey(ProjectTemplate, null=True, blank=True, related_name="+")
    start_date = models.DateField()
    due_date = models.DateField()
    status = models.CharField(max_length=10, choices=_choices(PROJECT_STATUSES), default="planning")
    description = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "number"], name="delivery_project_number"),
            models.CheckConstraint(condition=models.Q(due_date__gte=models.F("start_date")), name="delivery_dates"),
            models.CheckConstraint(condition=models.Q(status__in=PROJECT_STATUSES), name="delivery_project_status"),
            # L-11 backstop: a billable project always names an agreement (the application checks it is approved
            # and of the same client).
            models.CheckConstraint(
                condition=models.Q(billable=False) | models.Q(agreement__isnull=False),
                name="delivery_billable_agreement",
            ),
        ]


class ProjectMember(TenantModel):
    project = TenantForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    membership = TenantForeignKey("iam.Membership", related_name="+")
    responsibility = models.CharField(max_length=200, blank=True, default="")
    added_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "project", "membership"], name="delivery_member_uniq"),
        ]


class BudgetLine(TenantModel):
    """Planned hours by job role; money follows from the role's standard cost rate (COST only, never pay)."""

    project = TenantForeignKey(Project, on_delete=models.CASCADE, related_name="budget")
    job_role = TenantForeignKey("commercial.JobRole", related_name="+")
    minutes = models.PositiveIntegerField()

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "project", "job_role"], name="delivery_budget_uniq"),
        ]


class Phase(TenantModel):
    project = TenantForeignKey(Project, on_delete=models.CASCADE, related_name="phases")
    position = models.PositiveSmallIntegerField(default=0)
    name_en = models.CharField(max_length=200, blank=True, default="")
    name_ar = models.CharField(max_length=200, blank=True, default="")


class Milestone(TenantModel):
    project = TenantForeignKey(Project, on_delete=models.CASCADE, related_name="milestones")
    title = models.CharField(max_length=200)
    due_date = models.DateField()
    done = models.BooleanField(default=False)
    done_at = models.DateTimeField(null=True, blank=True)


class Risk(TenantModel):
    project = TenantForeignKey(Project, on_delete=models.CASCADE, related_name="risks")
    title = models.CharField(max_length=200)
    severity = models.CharField(max_length=8, choices=_choices(SEVERITIES), default="medium")
    mitigation = models.TextField(blank=True, default="")
    owner = TenantForeignKey("iam.Membership", related_name="+")  # a project member (D-9)
    closed = models.BooleanField(default=False)
    created_at = models.DateTimeField(default=clock.now)


class Task(TenantModel):
    project = TenantForeignKey(Project, null=True, blank=True, related_name="tasks")  # none: internal work
    phase = TenantForeignKey(Phase, null=True, blank=True, related_name="tasks")
    title = models.CharField(max_length=300)
    description = models.TextField(blank=True, default="")
    assignee = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    team = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")  # the assignee's, when set
    job_role = TenantForeignKey("commercial.JobRole", null=True, blank=True, related_name="+")
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    estimate_minutes = models.PositiveIntegerField(default=0)
    priority = models.CharField(max_length=8, choices=_choices(PRIORITIES), default="medium")
    status = models.CharField(max_length=12, choices=_choices(TASK_STATUSES), default="backlog")
    position = models.PositiveIntegerField(default=0)
    assigned_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    created_by = TenantForeignKey("iam.Membership", related_name="+")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(status__in=TASK_STATUSES), name="delivery_task_status"),
            models.CheckConstraint(
                condition=models.Q(due_date__isnull=True) | models.Q(start_date__isnull=True)
                | models.Q(due_date__gte=models.F("start_date")),
                name="delivery_task_dates",
            ),
            # Backlog means nobody yet; any other open state has an assignee.
            models.CheckConstraint(
                condition=~models.Q(status__in=("to_do", "in_progress", "in_review"))
                | models.Q(assignee__isnull=False),
                name="delivery_task_assigned",
            ),
        ]  # fmt: skip
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "project", "status"], name="delivery_task_project_idx"),
            models.Index(fields=["organization", "assignee", "status"], name="delivery_task_assignee_idx"),
        ]


class TaskSkill(TenantModel):
    task = TenantForeignKey(Task, on_delete=models.CASCADE, related_name="required_skills")
    skill = TenantForeignKey("people.Skill", related_name="+")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "task", "skill"], name="delivery_task_skill_uniq"),
        ]


class TaskDependency(TenantModel):
    """`task` starts after `depends_on` finishes (finish-to-start). Same project only; no cycles (D-4)."""

    task = TenantForeignKey(Task, on_delete=models.CASCADE, related_name="dependencies")
    depends_on = TenantForeignKey(Task, on_delete=models.CASCADE, related_name="dependents")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "task", "depends_on"], name="delivery_dependency_uniq"),
            models.CheckConstraint(
                condition=~models.Q(task=models.F("depends_on")), name="delivery_no_self_dependency"
            ),
        ]


class DeliverableType(TenantModel):
    """A department's kind of output (social post, video, article…) and the brief fields it requires (D-7)."""

    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    unit = TenantForeignKey("org.OrgUnit", null=True, blank=True, related_name="+")  # the department, if any
    fields = models.JSONField(default=list)  # [{"key", "label_en", "label_ar", "kind", "required", "choices"}]
    archived_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="delivery_dtype_has_a_name"),
        ]


class Deliverable(TenantModel):
    project = TenantForeignKey(Project, related_name="deliverables")
    task = TenantForeignKey(Task, null=True, blank=True, related_name="deliverables")
    deliverable_type = TenantForeignKey(DeliverableType, related_name="+")
    title = models.CharField(max_length=300)
    contributor = TenantForeignKey("iam.Membership", related_name="+")
    values = models.JSONField(default=dict)  # the type's workflow fields (the brief)
    status = models.CharField(max_length=20, choices=_choices(DELIVERABLE_STATUSES), default="draft")
    current_version = models.PositiveIntegerField(default=1)
    lock = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(status__in=DELIVERABLE_STATUSES), name="delivery_dlv_status"),
        ]


class DeliverableVersion(TenantModel):
    """Each submission is a version; a review decides that exact version. Changes requested open the next one."""

    deliverable = TenantForeignKey(Deliverable, on_delete=models.CASCADE, related_name="versions")
    number = models.PositiveIntegerField()
    file = TenantForeignKey("files.File", null=True, blank=True, related_name="+")
    link = models.URLField(max_length=1000, blank=True, default="")
    note = models.TextField(blank=True, default="")
    submitted_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    submitted_at = models.DateTimeField(null=True, blank=True)
    decision = models.CharField(max_length=20, blank=True, default="")  # approved / changes_requested
    reviewer = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    review_comment = models.TextField(blank=True, default="")
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "deliverable", "number"], name="delivery_version_uniq"),
            # D-6 backstop: the reviewer is never the one who submitted the version.
            models.CheckConstraint(
                condition=models.Q(reviewer__isnull=True) | ~models.Q(reviewer=models.F("submitted_by")),
                name="delivery_no_self_review",
            ),
        ]


class ClientReview(TenantModel):
    """One version of a deliverable, sent to the client to approve (FR-DEL-04). It never moves to another version: a
    changed asset needs a new request (N-4)."""

    deliverable = TenantForeignKey(Deliverable, on_delete=models.CASCADE, related_name="client_reviews")
    number = models.PositiveIntegerField()  # the version
    message = models.TextField(blank=True, default="")
    due_on = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=_choices(CLIENT_REVIEW_STATUSES), default="open")
    requested_by = TenantForeignKey("iam.Membership", related_name="+")
    requested_at = models.DateTimeField(default=clock.now)
    decided_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(status__in=CLIENT_REVIEW_STATUSES), name="delivery_review_state"),
            models.UniqueConstraint(
                fields=["organization", "deliverable", "number"],
                condition=~models.Q(status="withdrawn"),
                name="delivery_one_client_review",
            ),
        ]


class DeliverableComment(TenantModel):
    """A remark on a version. Internal unless its author says the client may read it (N-19)."""

    deliverable = TenantForeignKey(Deliverable, on_delete=models.CASCADE, related_name="comments")
    number = models.PositiveIntegerField()  # the version
    author = TenantForeignKey("iam.Membership", related_name="+")
    body = models.TextField()
    client_visible = models.BooleanField(default=False, db_default=False)
    created_at = models.DateTimeField(default=clock.now)


class Campaign(TenantModel):
    """A client campaign. The media budget is the client's money, kept apart from agency fees (L-16)."""

    company = TenantForeignKey("crm.Company", related_name="+")
    project = TenantForeignKey(Project, null=True, blank=True, related_name="campaigns")
    name = models.CharField(max_length=200)
    channels = models.JSONField(default=list)
    objective = models.CharField(max_length=300, blank=True, default="")
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=8, choices=_choices(CAMPAIGN_STATUSES), default="planned")
    extension_reason = models.TextField(blank=True, default="")
    media_budget_minor = models.BigIntegerField(default=0)
    currency = models.CharField(max_length=3, default="EGP")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(
                condition=models.Q(end_date__gte=models.F("start_date")), name="delivery_campaign_dates"
            ),
            models.CheckConstraint(condition=models.Q(media_budget_minor__gte=0), name="delivery_media_budget"),
            models.CheckConstraint(condition=models.Q(status__in=CAMPAIGN_STATUSES), name="delivery_campaign_status"),
        ]
