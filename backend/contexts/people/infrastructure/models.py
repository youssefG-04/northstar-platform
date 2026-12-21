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
    legal_entity = TenantForeignKey("finance.LegalEntity", null=True, blank=True, related_name="+")  # holidays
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
    """Organization-wide, or for the people of one legal entity (FR-PPL-02: calendars per legal entity)."""

    date = models.DateField()
    legal_entity = TenantForeignKey("finance.LegalEntity", null=True, blank=True, related_name="+")
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "date"],
                condition=models.Q(legal_entity__isnull=True),
                name="people_holiday_uniq",
            ),
            models.UniqueConstraint(
                fields=["organization", "date", "legal_entity"],
                condition=models.Q(legal_entity__isnull=False),
                name="people_holiday_entity_uniq",
            ),
            models.CheckConstraint(condition=~models.Q(name_en="", name_ar=""), name="people_holiday_has_a_name"),
        ]


# leave (S1.2; FR-PPL-02) ---------------------------------------------------------------------------------------

LEAVE_COUNTS = ("working", "calendar")  # maternity counts calendar days
LEAVE_STATUSES = ("pending", "approved", "rejected", "returned", "cancelled")
# carry_fix: the carryover corrected after the year it came from changed (the ledger is never edited)
LEDGER_KINDS = ("accrual", "carryover", "usage", "adjustment", "reversal", "carry_fix")
GRANTED_KINDS = ("accrual", "carryover", "carry_fix", "adjustment")


class LeaveType(TenantModel):
    code = models.SlugField(max_length=30)
    name_en = models.CharField(max_length=120, blank=True, default="")
    name_ar = models.CharField(max_length=120, blank=True, default="")
    paid = models.BooleanField(default=True)
    needs_balance = models.BooleanField(default=True)  # drawn from a yearly entitlement
    deducts_from = TenantForeignKey("self", null=True, blank=True, related_name="+")  # casual leave: from annual
    counts = models.CharField(max_length=10, choices=_choices(LEAVE_COUNTS), default="working")
    max_per_request = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)
    yearly_cap = models.DecimalField(max_digits=6, decimal_places=1, null=True, blank=True)  # own usage per year
    sensitive = models.BooleanField(default=False)  # sick leave: the reason is health data (HLTH)
    legal_note = models.CharField(max_length=300, blank=True, default="")
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(fields=["organization", "code"], name="people_leavetype_code_uniq"),
            models.CheckConstraint(condition=models.Q(counts__in=LEAVE_COUNTS), name="people_leavetype_counts"),
        ]


class LeavePolicy(TenantModel):
    """A leave type's entitlement from a date (FR-TEN-04): tiers by service years or age, and the carryover cap."""

    leave_type = TenantForeignKey(LeaveType, related_name="policies")
    valid_from = models.DateField()
    tiers = models.JSONField(default=list)  # [{"days": 21, "years": 1}, {"days": 30, "age": 50}]
    carryover_cap = models.DecimalField(max_digits=6, decimal_places=1, default=0)
    created_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["organization", "leave_type", "valid_from"], name="people_leavepolicy_uniq"
            ),
        ]


class LeaveRequest(TenantModel):
    membership = TenantForeignKey("iam.Membership", related_name="+")
    leave_type = TenantForeignKey(LeaveType, related_name="+")
    start_date = models.DateField()
    end_date = models.DateField()
    start_half = models.BooleanField(default=False)  # the first day is an afternoon only
    end_half = models.BooleanField(default=False)  # the last day is a morning only
    units = models.DecimalField(max_digits=6, decimal_places=1)
    per_year = models.JSONField(default=dict)  # {"2026": "1.0", "2027": "2.0"} (N-14)
    reason = models.TextField(blank=True, default="")  # HLTH when the type is sensitive
    status = models.CharField(max_length=10, choices=_choices(LEAVE_STATUSES), default="pending")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(default=clock.now)
    decided_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    cancel_reason = models.CharField(max_length=500, blank=True, default="")

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="people_leave_dates"),
            models.CheckConstraint(condition=models.Q(units__gt=0), name="people_leave_units"),
            models.CheckConstraint(condition=models.Q(status__in=LEAVE_STATUSES), name="people_leave_status"),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "membership", "start_date"], name="people_leave_person_idx"),
        ]


class LeaveLedgerEntry(TenantModel):
    """The balance ledger: balance = the sum of entries per person, balance type and year. Append-only (the app role
    may not update or delete): a correction is a new entry (adjustment or reversal)."""

    membership = TenantForeignKey("iam.Membership", related_name="+")
    leave_type = TenantForeignKey(LeaveType, related_name="+")  # the balance it counts against
    year = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=12, choices=_choices(LEDGER_KINDS))
    units = models.DecimalField(max_digits=7, decimal_places=1)  # signed: usage is negative
    request = TenantForeignKey(LeaveRequest, null=True, blank=True, related_name="+")
    note = models.CharField(max_length=300, blank=True, default="")
    created_by = TenantForeignKey("iam.Membership", null=True, blank=True, related_name="+")
    created_at = models.DateTimeField(default=clock.now)

    class Meta(TenantModel.Meta):
        constraints: ClassVar[list[Any]] = [
            *TenantModel.Meta.constraints,
            models.CheckConstraint(condition=models.Q(kind__in=LEDGER_KINDS), name="people_ledger_kind"),
            # One yearly grant and one carryover per person, type and year (idempotent jobs).
            models.UniqueConstraint(
                fields=["organization", "membership", "leave_type", "year", "kind"],
                condition=models.Q(kind__in=("accrual", "carryover")),
                name="people_ledger_one_grant",
            ),
        ]
        indexes: ClassVar[list[Any]] = [
            models.Index(fields=["organization", "membership", "leave_type", "year"], name="people_ledger_balance_idx"),
        ]
