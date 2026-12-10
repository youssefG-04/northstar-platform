"""People records from the legacy platform (FR-MIG-01; ADR-0051), loaded as they were, with their history, into a
new organization: the skill, position and seniority catalogues, employee profiles, pay, assessed skills, the work
week, leave types, leave requests and the leave ledger, and holidays. The importer (contexts.migration) calls it
inside the organization's tenant context and audits what it loads.

Imported leave types have no yearly policy: their balances are the legacy ones (entitlement, usage and any
unexplained difference as an adjustment), and HR sets the policy for the years to come.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from decimal import Decimal

from django.db.models import Count, Sum

from kernel import clock

from ..infrastructure.models import (
    Compensation,
    EmployeeProfile,
    Holiday,
    LeaveLedgerEntry,
    LeaveRequest,
    LeaveType,
    Position,
    PositionSkill,
    ProfileSkill,
    Seniority,
    Skill,
    WorkWeekPolicy,
)

NOTE = "Imported from the legacy platform"


@dataclass(frozen=True)
class PositionIn:
    id: uuid.UUID
    name_en: str
    skills: tuple[str, ...]


@dataclass(frozen=True)
class SeniorityIn:
    id: uuid.UUID
    name_en: str
    rank: int


@dataclass(frozen=True)
class ProfileIn:
    id: uuid.UUID
    membership_id: uuid.UUID
    employee_number: str
    position_id: uuid.UUID | None
    seniority_id: uuid.UUID | None
    manager_id: uuid.UUID | None  # the manager's membership
    employment_type: str
    work_mode: str
    start_date: date | None
    personal_phone: str = ""  # PERS: the legacy kept one phone per person, work or personal


@dataclass(frozen=True)
class PayIn:
    id: uuid.UUID
    membership_id: uuid.UUID
    amount_minor: int
    currency: str
    period: str
    effective_from: date
    reason: str


@dataclass(frozen=True)
class SkillIn:
    id: uuid.UUID
    profile_id: uuid.UUID
    skill: str
    level: int
    assessed_on: date | None


@dataclass(frozen=True)
class LeaveTypeIn:
    id: uuid.UUID
    code: str
    name_en: str
    paid: bool
    needs_balance: bool
    deducts_from_id: uuid.UUID | None
    counts: str
    sensitive: bool


@dataclass(frozen=True)
class LeaveIn:
    id: uuid.UUID
    membership_id: uuid.UUID
    leave_type_id: uuid.UUID
    start_date: date
    end_date: date
    units: Decimal
    status: str
    reason: str


@dataclass(frozen=True)
class LedgerIn:
    id: uuid.UUID
    membership_id: uuid.UUID
    leave_type_id: uuid.UUID  # the balance it counts against
    year: int
    kind: str
    units: Decimal
    request_id: uuid.UUID | None = None


@dataclass(frozen=True)
class HolidayIn:
    id: uuid.UUID
    day: date
    name_en: str


@dataclass(frozen=True)
class WorkWeekIn:
    valid_from: date
    days: tuple[int, ...]  # Monday = 0 ... Sunday = 6
    minutes_per_day: int


@dataclass(frozen=True)
class Records:
    skills: tuple[str, ...] = ()
    positions: tuple[PositionIn, ...] = ()
    seniorities: tuple[SeniorityIn, ...] = ()
    profiles: tuple[ProfileIn, ...] = ()
    pay: tuple[PayIn, ...] = ()
    assessed: tuple[SkillIn, ...] = ()
    work_week: WorkWeekIn | None = None
    leave_types: tuple[LeaveTypeIn, ...] = ()
    leave: tuple[LeaveIn, ...] = ()
    ledger: tuple[LedgerIn, ...] = ()
    holidays: tuple[HolidayIn, ...] = ()


def _on(day: date | None) -> datetime:
    return datetime.combine(day, time(), tzinfo=UTC) if day else clock.now()


def load(records: Records, *, by: uuid.UUID, legal_entity_id: uuid.UUID) -> dict[str, int]:
    """`by` is the membership the records name as their author (who recorded pay, who assessed a skill)."""
    skills: dict[str, uuid.UUID] = {}
    names = [*records.skills, *(s for p in records.positions for s in p.skills), *(a.skill for a in records.assessed)]
    for name in names:
        key = name.strip().casefold()
        if key and key not in skills:
            skill = Skill(name_en=name.strip()[:120])
            skill.save(force_insert=True)
            skills[key] = skill.id
    for p in records.positions:
        Position(id=p.id, name_en=p.name_en.strip()[:120]).save(force_insert=True)
        needed = dict.fromkeys(skills[s.strip().casefold()] for s in p.skills if s.strip())
        PositionSkill.objects.bulk_create([PositionSkill(position_id=p.id, skill_id=s) for s in needed])
    Seniority.objects.bulk_create(
        [Seniority(id=s.id, name_en=s.name_en.strip()[:120], rank=s.rank) for s in records.seniorities]
    )
    EmployeeProfile.objects.bulk_create(
        [
            EmployeeProfile(
                id=p.id, membership_id=p.membership_id, employee_number=p.employee_number[:40],
                position_id=p.position_id, seniority_id=p.seniority_id, manager_id=p.manager_id,
                employment_type=p.employment_type, work_mode=p.work_mode, start_date=p.start_date,
                legal_entity_id=legal_entity_id, personal_phone=p.personal_phone[:40],
            )
            for p in records.profiles
        ]
    )  # fmt: skip
    Compensation.objects.bulk_create(
        [
            Compensation(
                id=c.id, membership_id=c.membership_id, amount_minor=c.amount_minor, currency=c.currency,
                period=c.period, effective_from=c.effective_from, reason=c.reason[:300], recorded_by_id=by,
            )
            for c in records.pay
        ]
    )  # fmt: skip
    ProfileSkill.objects.bulk_create(
        [
            ProfileSkill(id=a.id, profile_id=a.profile_id, skill_id=skills[a.skill.strip().casefold()], level=a.level,
                         assessed_by_id=by, assessed_at=_on(a.assessed_on))
            for a in records.assessed
        ]
    )  # fmt: skip
    if records.work_week is not None:
        w = records.work_week
        WorkWeekPolicy(valid_from=w.valid_from, days=list(w.days), minutes_per_day=w.minutes_per_day).save(
            force_insert=True
        )
    for t in sorted(records.leave_types, key=lambda t: t.deducts_from_id is not None):  # balances first
        LeaveType(
            id=t.id, code=t.code, name_en=t.name_en.strip()[:120], paid=t.paid, needs_balance=t.needs_balance,
            deducts_from_id=t.deducts_from_id, counts=t.counts, sensitive=t.sensitive, legal_note="",
        ).save(force_insert=True)  # fmt: skip
    LeaveRequest.objects.bulk_create(
        [
            LeaveRequest(
                id=r.id, membership_id=r.membership_id, leave_type_id=r.leave_type_id, start_date=r.start_date,
                end_date=r.end_date, units=r.units, per_year={str(r.start_date.year): str(r.units)}, reason=r.reason,
                status=r.status,
            )
            for r in records.leave
        ]
    )  # fmt: skip
    LeaveLedgerEntry.objects.bulk_create(
        [
            LeaveLedgerEntry(
                id=e.id, membership_id=e.membership_id, leave_type_id=e.leave_type_id, year=e.year, kind=e.kind,
                units=e.units, request_id=e.request_id, note=NOTE,
            )
            for e in records.ledger
        ]
    )  # fmt: skip
    Holiday.objects.bulk_create(
        [
            Holiday(id=h.id, date=h.day, legal_entity_id=legal_entity_id, name_en=h.name_en[:120])
            for h in records.holidays
        ]
    )
    return {
        "skills": len(skills), "positions": len(records.positions), "seniorities": len(records.seniorities),
        "profiles": len(records.profiles), "pay": len(records.pay), "assessed_skills": len(records.assessed),
        "leave_types": len(records.leave_types), "leave_requests": len(records.leave),
        "leave_ledger": len(records.ledger), "holidays": len(records.holidays),
    }  # fmt: skip


@dataclass(frozen=True)
class Totals:
    profiles: int
    monthly_pay_minor: int
    balances: dict[tuple[uuid.UUID, int], Decimal]  # (membership, year) -> units on its balance types


def totals() -> Totals:
    """For the post-load reconciliation."""
    balances: dict[tuple[uuid.UUID, int], Decimal] = defaultdict(Decimal)
    rows = (
        LeaveLedgerEntry.objects.values("membership_id", "year").annotate(units=Sum("units"), n=Count("id"))
    )  # fmt: skip
    for row in rows:
        balances[(row["membership_id"], row["year"])] += Decimal(row["units"] or 0)
    pay = Compensation.objects.filter(period="monthly").aggregate(s=Sum("amount_minor"))["s"] or 0
    return Totals(EmployeeProfile.objects.count(), int(pay), dict(balances))
