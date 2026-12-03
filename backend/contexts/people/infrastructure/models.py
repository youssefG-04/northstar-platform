"""People (S1.1): positions, seniorities and skills; employee profiles (with `PERS` fields and encrypted identity
numbers); dated compensation (`COMP`); and the organization's working calendar (work-week policies and holidays)."""

from typing import Any, ClassVar

from django.db import models

from kernel import clock
from kernel.fields import TenantForeignKey
from kernel.models import TenantModel

EMPLOYMENT_TYPES = ("full_time", "part_time", "contractor", "intern")
WORK_MODES = ("office", "remote", "hybrid")
PAY_PERIODS = ("monthly", "annual", "hourly")


def _choices(values: tuple[str, ...]) -> list[tuple[str, str]]:
    return [(v, v) for v in values]


class _Named(TenantModel):
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        abstract = True


class Skill(_Named):
    category = models.CharField(max_length=80, blank=True, default="")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="people_skill_has_a_name"),
        ]


class Position(_Named):
    """A job title, with the skills it requires."""

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="people_position_has_a_name"),
        ]


class PositionSkill(TenantModel):
    position = TenantForeignKey(Position, on_delete=models.CASCADE, related_name="required_skills")
    skill = TenantForeignKey(Skill, related_name="+")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "position", "skill"], name="people_position_skill_uniq"),
        ]


class Seniority(_Named):
    rank = models.PositiveSmallIntegerField(default=0)  # ordering: junior < mid < senior ...

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="people_seniority_has_a_name"),
        ]


class EmployeeProfile(TenantModel):
    """One per staff membership. Team and department come from the organization structure (home unit); the team
    lead from its leadership. Personal fields are class `PERS`; identity numbers are also encrypted (ADR-0031)."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    employee_number = models.CharField(max_length=40, blank=True, default="")
    position = TenantForeignKey(Position, null=True, blank=True, related_name="+")
    seniority = TenantForeignKey(Seniority, null=True, blank=True, related_name="+")
    manager = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    employment_type = models.CharField(max_length=12, choices=_choices(EMPLOYMENT_TYPES), default="full_time")
    work_mode = models.CharField(max_length=8, choices=_choices(WORK_MODES), default="office")
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    capacity_percent = models.PositiveSmallIntegerField(default=100)  # share of the organization's work week
    work_phone = models.CharField(max_length=40, blank=True, default="")
    # PERS
    birth_date = models.DateField(null=True, blank=True)
    personal_email = models.CharField(max_length=254, blank=True, default="")
    personal_phone = models.CharField(max_length=40, blank=True, default="")
    address = models.TextField(blank=True, default="")
    emergency_contact_name = models.CharField(max_length=200, blank=True, default="")
    emergency_contact_phone = models.CharField(max_length=40, blank=True, default="")
    national_id_encrypted = models.TextField(blank=True, default="")
    national_id_index = models.CharField(max_length=64, blank=True, default="")  # HMAC, for duplicates only
    passport_encrypted = models.TextField(blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership"], name="people_profile_one_per_member"),
            models.UniqueConstraint(
                fields=["organization", "employee_number"], condition=~models.Q(employee_number=""),
                name="people_profile_employee_number_uniq",
            ),
            models.UniqueConstraint(
                fields=["organization", "national_id_index"], condition=~models.Q(national_id_index=""),
                name="people_profile_national_id_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(capacity_percent__gte=0, capacity_percent__lte=100), name="people_profile_capacity"
            ),
            models.CheckConstraint(
                condition=models.Q(end_date__isnull=True) | models.Q(start_date__isnull=True)
                | models.Q(end_date__gte=models.F("start_date")),
                name="people_profile_dates",
            ),
            models.CheckConstraint(condition=models.Q(employment_type__in=EMPLOYMENT_TYPES), name="people_type"),
            models.CheckConstraint(condition=models.Q(work_mode__in=WORK_MODES), name="people_work_mode"),
        ]  # fmt: skip


class ProfileSkill(TenantModel):
    """An assessed skill. Unassessed skills have no row: unknown, never zero (legacy planner rule)."""

    profile = TenantForeignKey(EmployeeProfile, on_delete=models.CASCADE, related_name="skills")
    skill = TenantForeignKey(Skill, related_name="+")
    level = models.PositiveSmallIntegerField()  # 1 (basic) .. 5 (expert)
    assessed_by = TenantForeignKey("iam.Membership", related_name="+")
    assessed_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "profile", "skill"], name="people_profile_skill_uniq"),
            models.CheckConstraint(condition=models.Q(level__gte=1, level__lte=5), name="people_skill_level"),
        ]


class Compensation(TenantModel):
    """Pay (`COMP`), effective-dated and never edited in place: a change is a new row. Costing never uses it
    (role-based standard cost rates do), and payroll is out of scope."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    amount_minor = models.BigIntegerField()
    currency = models.CharField(max_length=3)
    period = models.CharField(max_length=8, choices=_choices(PAY_PERIODS))
    effective_from = models.DateField()
    reason = models.CharField(max_length=300, blank=True, default="")
    recorded_by = TenantForeignKey("iam.Membership", related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "membership", "effective_from"], name="people_comp_uniq"),
            models.CheckConstraint(condition=models.Q(amount_minor__gte=0), name="people_comp_positive"),
            models.CheckConstraint(condition=models.Q(period__in=PAY_PERIODS), name="people_comp_period"),
        ]


class WorkWeekPolicy(TenantModel):
    """The organization's work week from a date (FR-TEN-04). Policies in force are never changed (N-21)."""

    valid_from = models.DateField()
    days = models.JSONField()  # weekday numbers, Monday = 0 ... Sunday = 6
    minutes_per_day = models.PositiveSmallIntegerField()
    created_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "valid_from"], name="people_workweek_uniq"),
        ]


class Holiday(TenantModel):
    date = models.DateField()
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "date"], name="people_holiday_uniq"),
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="people_holiday_has_a_name"),
        ]
