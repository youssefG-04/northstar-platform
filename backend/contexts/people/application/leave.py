"""Leave (S1.2; FR-PPL-02, A-7, A-8, N-12, N-13, N-14, SOD-1).

- Types with dated entitlement policies; defaults from Egypt's Labour Law No. 14 of 2025, flagged for legal review.
  Sick leave has no seeded entitlement: the organization sets it.
- The balance is a ledger (accrual, carryover, usage, adjustment, reversal), append-only, per person, balance type
  and year. The yearly grant and carryover are posted on first use of a year (idempotent). A later change to a year
  (leave approved or cancelled, a balance adjusted) corrects the carryover of every later year already opened.
- A request covers counted working days (calendar days for maternity) and must state exactly that many (A-7); it may
  not overlap the person's pending or approved leave; casual leave draws on annual leave with its own caps.
- The approval chain comes from the approvals engine (versioned policy). Only the final approval posts usage, split
  by year (N-14), and re-checks the balance atomically (A-8). Cancelling approved leave posts reversals (N-13).
- Approved leave reduces capacity and nothing else (N-12). Sick-leave reasons are health data (HLTH).
"""

import uuid
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Sum

from contexts.approvals.application import engine as approvals
from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.leave import LeaveError, Tier, completed_years, counted_days, entitlement, overlaps, prorate, total
from ..infrastructure.models import (
    GRANTED_KINDS,
    EmployeeProfile,
    LeaveLedgerEntry,
    LeavePolicy,
    LeaveRequest,
    LeaveType,
)
from . import calendar
from .taxonomy import invalid

REQUEST = "people.leave:request"
APPROVE = "people.leave:approve"
READ = "people.leave:read"
# Codes the screens translate: a seeded default (Egypt's Labour Law No. 14 of 2025) to review with a legal adviser,
# or a type seeded without an entitlement because sources on the law disagree (sick leave).
LEGAL_NOTE = "review_legal"
REQUEST_TYPE = "leave"


# defaults ------------------------------------------------------------------------------------------------------


DEFAULTS: tuple[dict[str, Any], ...] = (
    {"code": "annual", "name_en": "Annual leave", "name_ar": "إجازة اعتيادية", "needs_balance": True,
     "tiers": [{"days": 15, "years": 0}, {"days": 21, "years": 1}, {"days": 30, "years": 10}, {"days": 30, "age": 50}]},
    {"code": "casual", "name_en": "Casual leave", "name_ar": "إجازة عارضة", "needs_balance": True,
     "deducts_from": "annual", "max_per_request": 2, "yearly_cap": 7},
    {"code": "sick", "name_en": "Sick leave", "name_ar": "إجازة مرضية", "needs_balance": False, "sensitive": True,
     "legal_note": "no_default_entitlement"},
    {"code": "maternity", "name_en": "Maternity leave", "name_ar": "إجازة وضع", "needs_balance": False,
     "counts": "calendar", "max_per_request": 120},
    {"code": "paternity", "name_en": "Paternity leave", "name_ar": "إجازة أبوة", "needs_balance": False,
     "max_per_request": 1},
    {"code": "unpaid", "name_en": "Unpaid leave", "name_ar": "إجازة بدون أجر", "needs_balance": False, "paid": False},
)  # fmt: skip


def ensure_defaults() -> None:
    if LeaveType.objects.exists():
        return
    try:
        with transaction.atomic():
            created: dict[str, LeaveType] = {}
            for spec in DEFAULTS:
                row = LeaveType(
                    code=spec["code"], name_en=spec["name_en"], name_ar=spec["name_ar"],
                    paid=spec.get("paid", True), needs_balance=spec["needs_balance"],
                    deducts_from=created.get(spec.get("deducts_from", "")), counts=spec.get("counts", "working"),
                    max_per_request=spec.get("max_per_request"), yearly_cap=spec.get("yearly_cap"),
                    sensitive=spec.get("sensitive", False), legal_note=spec.get("legal_note", LEGAL_NOTE),
                )  # fmt: skip
                row.save(force_insert=True)
                created[row.code] = row
                if spec.get("tiers"):
                    LeavePolicy(leave_type=row, valid_from=date(2025, 9, 1), tiers=spec["tiers"]).save(
                        force_insert=True
                    )
    except IntegrityError:
        pass  # seeded concurrently


# types and policies --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class PolicyView:
    id: uuid.UUID
    valid_from: date
    tiers: list[dict[str, Any]]
    carryover_cap: Decimal


@dataclass(frozen=True)
class TypeView:
    id: uuid.UUID
    code: str
    name_en: str
    name_ar: str
    paid: bool
    needs_balance: bool
    deducts_from: str
    counts: str
    max_per_request: Decimal | None
    yearly_cap: Decimal | None
    sensitive: bool
    legal_note: str
    archived: bool
    policies: list[PolicyView]


def list_types() -> list[TypeView]:
    ensure_defaults()
    types = list(LeaveType.objects.order_by("created_at", "code"))
    codes: dict[uuid.UUID | None, str] = {t.id: t.code for t in types}
    policies = list(LeavePolicy.objects.order_by("valid_from"))
    return [
        TypeView(t.id, t.code, t.name_en, t.name_ar, t.paid, t.needs_balance, codes.get(t.deducts_from_id, ""),
                 t.counts, t.max_per_request, t.yearly_cap, t.sensitive, t.legal_note, t.archived_at is not None,
                 [PolicyView(p.id, p.valid_from, p.tiers, p.carryover_cap)
                  for p in policies if p.leave_type_id == t.id])
        for t in types
    ]  # fmt: skip


def _decimal(data: Mapping[str, Any], name: str, *, allow_none: bool = True) -> Decimal | None:
    value = data.get(name)
    if value in (None, ""):
        if allow_none:
            return None
        raise invalid((name, "required"))
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise invalid((name, "invalid")) from None
    if number < 0 or number > 1000 or number % Decimal("0.5"):
        raise invalid((name, "invalid"))
    return number


def save_type(actor: Actor, type_id: uuid.UUID | None, data: Mapping[str, Any]) -> TypeView:
    ensure_defaults()
    row = LeaveType() if type_id is None else LeaveType.objects.filter(id=type_id).first()
    if row is None:
        raise Problem("not_found")
    if type_id is None:
        code = str(data.get("code") or "").strip().lower()
        if not code.replace("_", "").isalnum() or len(code) > 30:
            raise invalid(("code", "invalid_code"))
        row.code = code
    en, ar = str(data.get("name_en") or "").strip()[:120], str(data.get("name_ar") or "").strip()[:120]
    if not (en or ar):
        raise invalid(("name_en", "name_required"))
    row.name_en, row.name_ar = en, ar
    for flag in ("paid", "needs_balance", "sensitive"):
        if flag in data:
            setattr(row, flag, bool(data[flag]))
    if "counts" in data:
        if data["counts"] not in ("working", "calendar"):
            raise invalid(("counts", "invalid_choice"))
        row.counts = data["counts"]
    for name in ("max_per_request", "yearly_cap"):
        if name in data:
            setattr(row, name, _decimal(data, name))
    if "deducts_from" in data:
        parent = LeaveType.objects.filter(code=data["deducts_from"]).first() if data["deducts_from"] else None
        if data["deducts_from"] and (parent is None or parent.id == row.id or parent.deducts_from_id):
            raise invalid(("deducts_from", "invalid_choice"))
        row.deducts_from = parent
    if data.get("archived") is not None:
        row.archived_at = (row.archived_at or clock.now()) if data["archived"] else None
    try:
        with transaction.atomic():
            row.save()
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "code", "code": "duplicate"}]) from None
    audit.record("people.leave_type.saved", "leave_type", row.id, {"code": row.code}, actor_id=actor.identity_id)
    return next(t for t in list_types() if t.id == row.id)


def add_policy(actor: Actor, type_id: uuid.UUID, data: Mapping[str, Any]) -> TypeView:
    """A new entitlement from a future date (what is in force never changes; FR-TEN-04)."""
    leave_type = LeaveType.objects.filter(id=type_id).first()
    if leave_type is None:
        raise Problem("not_found")
    try:
        valid_from = date.fromisoformat(str(data["valid_from"]))
    except (KeyError, ValueError):
        raise invalid(("valid_from", "invalid_date")) from None
    if valid_from <= clock.now().date():
        raise invalid(("valid_from", "must_be_future"))
    tiers = []
    for raw in data.get("tiers") or []:
        days = _decimal(raw, "days", allow_none=False)
        years = int(raw.get("years") or 0)
        age = int(raw["age"]) if raw.get("age") not in (None, "") else None
        if not 0 <= years <= 60 or (age is not None and not 16 <= age <= 80):
            raise invalid(("tiers", "invalid"))
        tiers.append({"days": float(days or 0), "years": years, **({"age": age} if age is not None else {})})
    if not tiers:
        raise invalid(("tiers", "required"))
    policy = LeavePolicy(leave_type=leave_type, valid_from=valid_from, tiers=tiers,
                         carryover_cap=_decimal(data, "carryover_cap") or 0,
                         created_by_id=actor.membership_id)  # fmt: skip
    try:
        with transaction.atomic():
            policy.save(force_insert=True)
    except IntegrityError:
        raise Problem("conflict.duplicate", errors=[{"field": "valid_from", "code": "duplicate"}]) from None
    audit.record("people.leave_policy.added", "leave_type", leave_type.id,
                 {"valid_from": valid_from.isoformat(), "tiers": tiers}, actor_id=actor.identity_id)  # fmt: skip
    return next(t for t in list_types() if t.id == leave_type.id)


# the ledger ----------------------------------------------------------------------------------------------------


def _policy_on(leave_type: LeaveType, day: date) -> LeavePolicy | None:
    return LeavePolicy.objects.filter(leave_type=leave_type, valid_from__lte=day).order_by("-valid_from").first()


def _profile(membership_id: uuid.UUID) -> EmployeeProfile:
    from .profiles import ensure_profiles

    profile = EmployeeProfile.objects.filter(membership_id=membership_id).first()
    if profile is None:
        ensure_profiles()
        profile = EmployeeProfile.objects.filter(membership_id=membership_id).first()
    if profile is None:
        raise Problem("not_found")
    return profile


def _balance(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> Decimal:
    value = LeaveLedgerEntry.objects.filter(membership_id=membership_id, leave_type=leave_type, year=year).aggregate(
        s=Sum("units")
    )["s"]
    return Decimal(value or 0)


def _carried(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> Decimal:
    value = LeaveLedgerEntry.objects.filter(
        membership_id=membership_id, leave_type=leave_type, year=year, kind__in=("carryover", "carry_fix")
    ).aggregate(s=Sum("units"))["s"]
    return Decimal(value or 0)


def _carry_target(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> Decimal:
    """What `year` should hold from the year before: its balance as it stands now, within the policy's cap."""
    policy = _policy_on(leave_type, date(year, 1, 1)) or _policy_on(leave_type, date(year, 12, 31))
    if policy is None or policy.carryover_cap <= 0:
        return Decimal(0)
    return min(max(_balance(membership_id, leave_type, year - 1), Decimal(0)), policy.carryover_cap)


def _opened(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> bool:
    return LeaveLedgerEntry.objects.filter(
        membership_id=membership_id, leave_type=leave_type, year=year, kind="accrual"
    ).exists()


def _reconcile_carry(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> bool:
    """Bring the carryover into `year` in line with the year before. The first posting is the carryover; any later
    change (leave approved, cancelled or adjusted in the year before once this one has opened) is a carry_fix entry
    for the difference. Returns whether anything was posted."""
    if _carry_target(membership_id, leave_type, year) == _carried(membership_id, leave_type, year):
        return False
    # Serialize per person: two corrections computed at once would each post the same difference.
    EmployeeProfile.objects.select_for_update().filter(membership_id=membership_id).first()
    difference = _carry_target(membership_id, leave_type, year) - _carried(membership_id, leave_type, year)
    if difference == 0:
        return False
    first = not LeaveLedgerEntry.objects.filter(
        membership_id=membership_id, leave_type=leave_type, year=year, kind="carryover"
    ).exists()
    entry = LeaveLedgerEntry(membership_id=membership_id, leave_type=leave_type, year=year,
                             kind="carryover" if first else "carry_fix", units=difference,
                             note=f"from {year - 1}" if first else f"{year - 1} changed")  # fmt: skip
    try:
        with transaction.atomic():
            entry.save(force_insert=True)
    except IntegrityError:
        return False  # the first carryover was posted concurrently
    return True


def carry_forward(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> None:
    """After an entry posted to `year`: correct the carryover of every later year already opened, in turn (a change
    to one year's carryover changes that year's balance, and so the next carryover)."""
    if not leave_type.needs_balance or leave_type.deducts_from_id:
        return
    following = year + 1
    while _opened(membership_id, leave_type, following):
        _reconcile_carry(membership_id, leave_type, following)
        following += 1


def ensure_year(membership_id: uuid.UUID, leave_type: LeaveType, year: int) -> None:
    """Post the yearly grant (pro-rated in the year of joining) once, and keep the carryover from the year before in
    line with that year's balance."""
    if not leave_type.needs_balance or leave_type.deducts_from_id:
        return
    profile = _profile(membership_id)
    policy = _policy_on(leave_type, date(year, 1, 1)) or _policy_on(leave_type, date(year, 12, 31))
    if policy is None:
        return
    entries = []
    if not LeaveLedgerEntry.objects.filter(membership_id=membership_id, leave_type=leave_type, year=year,
                                           kind="accrual").exists():  # fmt: skip
        on = date(year, 1, 1)
        service = completed_years(profile.start_date, on)
        age = completed_years(profile.birth_date, on) if profile.birth_date else None
        tiers = [Tier(Decimal(str(t["days"])), int(t.get("years") or 0), t.get("age")) for t in policy.tiers]
        days = prorate(entitlement(tiers, service_years=service, age=age), profile.start_date, year)
        entries.append(LeaveLedgerEntry(membership_id=membership_id, leave_type=leave_type, year=year, kind="accrual",
                                        units=days, note=f"{year} entitlement"))  # fmt: skip
    for entry in entries:
        try:
            with transaction.atomic():
                entry.save(force_insert=True)
        except IntegrityError:
            pass  # posted concurrently (one grant per year)
    _reconcile_carry(membership_id, leave_type, year)


def _balance_type(leave_type: LeaveType) -> LeaveType:
    parent = leave_type.deducts_from if leave_type.deducts_from_id else None
    return parent if parent is not None else leave_type


@dataclass(frozen=True)
class BalanceView:
    leave_type_id: uuid.UUID
    code: str
    name_en: str
    name_ar: str
    year: int
    granted: Decimal
    used: Decimal
    pending: Decimal
    available: Decimal


def balances(actor: Actor, membership_id: uuid.UUID | None, year: int | None) -> list[BalanceView]:
    person = membership_id or actor.membership_id
    _readable_person(actor, person)
    ensure_defaults()
    on = year or clock.now().date().year
    out = []
    for t in LeaveType.objects.filter(needs_balance=True, deducts_from__isnull=True, archived_at__isnull=True):
        ensure_year(person, t, on)
        rows = LeaveLedgerEntry.objects.filter(membership_id=person, leave_type=t, year=on)
        # Granted: the yearly grant, carryover (with its corrections) and adjustments; used: usage net of reversals.
        granted = Decimal(rows.filter(kind__in=GRANTED_KINDS).aggregate(s=Sum("units"))["s"] or 0)
        used = -Decimal(rows.filter(kind__in=("usage", "reversal")).aggregate(s=Sum("units"))["s"] or 0)
        pending = _pending_units(person, t, on)
        out.append(
            BalanceView(t.id, t.code, t.name_en, t.name_ar, on, granted, used, pending, granted - used - pending)
        )
    return out


def _pending_units(person: uuid.UUID, balance_type: LeaveType, year: int) -> Decimal:
    total_units = Decimal(0)
    for r in LeaveRequest.objects.filter(membership_id=person, status="pending").select_related("leave_type"):
        if _balance_type(r.leave_type).id == balance_type.id:
            total_units += Decimal(str(r.per_year.get(str(year), "0")))
    return total_units


# requests --------------------------------------------------------------------------------------------------------


def _readable_person(actor: Actor, person: uuid.UUID) -> None:
    if person == actor.membership_id:
        return
    if not EmployeeProfile.objects.filter(scope_filter(actor, APPROVE, EmployeeProfile), membership_id=person).exists():
        raise Problem("not_found")


@dataclass(frozen=True)
class Counted:
    units: Decimal
    per_year: dict[int, Decimal]


def _count(
    person: uuid.UUID, leave_type: LeaveType, start: date, end: date, start_half: bool, end_half: bool
) -> Counted:
    profile = _profile(person)
    from .profiles import entity_of

    working: Callable[[date], bool] = (
        (lambda day: True) if leave_type.counts == "calendar"  # maternity: calendar days
        else calendar.is_working_day_fn(start, end, entity_of(profile))
    )  # fmt: skip
    try:
        per_year = counted_days(start, end, is_working_day=working, start_half=start_half, end_half=end_half)
    except LeaveError as exc:
        raise invalid(("end_date", str(exc))) from None
    return Counted(total(per_year), per_year)


def _parse(data: Mapping[str, Any]) -> tuple[LeaveType, date, date, bool, bool]:
    ensure_defaults()
    try:
        type_id = uuid.UUID(str(data.get("leave_type_id")))
    except ValueError:
        raise invalid(("leave_type_id", "invalid_choice")) from None
    leave_type = LeaveType.objects.filter(id=type_id, archived_at__isnull=True).first()
    if leave_type is None:
        raise invalid(("leave_type_id", "invalid_choice"))
    try:
        start = date.fromisoformat(str(data["start_date"]))
        end = date.fromisoformat(str(data["end_date"]))
    except (KeyError, ValueError):
        raise invalid(("start_date", "invalid_date")) from None
    return leave_type, start, end, bool(data.get("start_half")), bool(data.get("end_half"))


@dataclass(frozen=True)
class PreviewView:
    units: Decimal
    per_year: dict[str, Decimal]
    available_after: Decimal | None
    problems: list[str]


def _problems(person: uuid.UUID, leave_type: LeaveType, start: date, end: date, counted: Counted,
              ignore: uuid.UUID | None = None) -> list[str]:  # fmt: skip
    problems = []
    active = LeaveRequest.objects.filter(membership_id=person, status__in=("pending", "approved"))
    if ignore:
        active = active.exclude(id=ignore)
    if overlaps(start, end, list(active.values_list("start_date", "end_date"))):
        problems.append("overlaps_existing_leave")  # A-7
    if leave_type.max_per_request is not None and counted.units > leave_type.max_per_request:
        problems.append("over_max_per_request")
    if leave_type.yearly_cap is not None:
        for year, units in counted.per_year.items():
            taken = Decimal(0)
            for r in active.filter(leave_type=leave_type):
                taken += Decimal(str(r.per_year.get(str(year), "0")))
            if taken + units > leave_type.yearly_cap:
                problems.append("over_yearly_cap")
                break
    if leave_type.needs_balance:
        balance_type = _balance_type(leave_type)
        for year, units in counted.per_year.items():
            ensure_year(person, balance_type, year)
            available = _balance(person, balance_type, year) - _pending_units(person, balance_type, year)
            if ignore:
                own = LeaveRequest.objects.filter(id=ignore, status="pending").first()
                if own is not None:
                    available += Decimal(str(own.per_year.get(str(year), "0")))
            if units > available:
                problems.append("insufficient_balance")
                break
    return problems


def preview(actor: Actor, data: Mapping[str, Any]) -> PreviewView:
    leave_type, start, end, start_half, end_half = _parse(data)
    counted = _count(actor.membership_id, leave_type, start, end, start_half, end_half)
    problems = _problems(actor.membership_id, leave_type, start, end, counted)
    after = None
    if leave_type.needs_balance:
        balance_type = _balance_type(leave_type)
        year = start.year
        ensure_year(actor.membership_id, balance_type, year)
        pending = _pending_units(actor.membership_id, balance_type, year)
        after = _balance(actor.membership_id, balance_type, year) - pending - counted.per_year.get(year, Decimal(0))
    return PreviewView(counted.units, {str(k): v for k, v in counted.per_year.items()}, after, problems)


def request_leave(actor: Actor, data: Mapping[str, Any]) -> uuid.UUID:
    """A-7: the stated units must equal the counted days; no overlap; caps and balance; the chain from policy."""
    leave_type, start, end, start_half, end_half = _parse(data)
    person = actor.membership_id
    counted = _count(person, leave_type, start, end, start_half, end_half)
    try:
        stated = Decimal(str(data.get("units")))
    except InvalidOperation:
        raise invalid(("units", "invalid")) from None
    if stated != counted.units:
        raise invalid(("units", "units_mismatch"))  # A-7: units must match the counted days
    problems = _problems(person, leave_type, start, end, counted)
    if problems:
        raise invalid(*[("start_date" if p == "overlaps_existing_leave" else "units", p) for p in problems])
    row = LeaveRequest(
        membership_id=person, leave_type=leave_type, start_date=start, end_date=end, start_half=start_half,
        end_half=end_half, units=counted.units, per_year={str(k): str(v) for k, v in counted.per_year.items()},
        reason=str(data.get("reason") or "").strip()[:2000],
    )  # fmt: skip
    row.save(force_insert=True)
    who = directory.members([person]).get(person)
    approvals.submit(
        REQUEST_TYPE, row.id, version=row.version, requester=person,
        summary=f"{who.name if who else ''}: {leave_type.name_en or leave_type.name_ar} {start.isoformat()} to "
                f"{end.isoformat()} ({counted.units})",
        summary_ar=f"{who.name if who else ''}: {leave_type.name_ar or leave_type.name_en} من {start.isoformat()} "
                   f"إلى {end.isoformat()} ({counted.units})",
        attributes={"days": float(counted.units), "paid": 1 if leave_type.paid else 0},
    )  # fmt: skip
    audit.record("people.leave.requested", "leave_request", row.id,
                 {"type": leave_type.code, "start": start.isoformat(), "end": end.isoformat(),
                  "units": str(counted.units)}, actor_id=actor.identity_id)  # fmt: skip
    return row.id


def on_decided(actor: Actor, request_id: uuid.UUID, decision: str, comment: str) -> None:
    """The engine's final outcome. Approval posts usage per year atomically after re-checking the balance (A-8)."""
    row = (
        LeaveRequest.objects.select_for_update(of=("self",))
        .select_related("leave_type", "leave_type__deducts_from")
        .get(id=request_id)
    )
    if row.status != "pending":
        raise Problem("state.invalid_transition", "This leave request is no longer pending.")
    now = clock.now()
    if decision != "approve":
        row.status, row.decided_at = "rejected", now
        row.version += 1
        row.save()
        audit.record("people.leave.rejected", "leave_request", row.id, {"comment": comment}, actor_id=actor.identity_id)
        return
    leave_type = row.leave_type
    if leave_type.needs_balance:
        balance_type = _balance_type(leave_type)
        # A-8: the balance is checked again at the final approval (other requests may have been approved since).
        for year, units in row.per_year.items():
            ensure_year(row.membership_id, balance_type, int(year))
            if Decimal(units) > _balance(row.membership_id, balance_type, int(year)):
                raise Problem("validation.invalid", "The balance is no longer enough.",
                              errors=[{"field": "units", "code": "insufficient_balance"}])  # fmt: skip
        for year, units in sorted(row.per_year.items()):  # N-14: usage per year
            LeaveLedgerEntry(membership_id=row.membership_id, leave_type=balance_type, year=int(year), kind="usage",
                             units=-Decimal(units), request=row, created_by_id=actor.membership_id,
                             note=f"{leave_type.code} {row.start_date.isoformat()}",
                             ).save(force_insert=True)  # fmt: skip
            carry_forward(row.membership_id, balance_type, int(year))  # leave taken late in a year already closed
    row.status, row.decided_at = "approved", now
    row.version += 1
    row.save()
    audit.record("people.leave.approved", "leave_request", row.id, {"units": str(row.units)},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("people.leave_approved", {
        "request_id": str(row.id), "membership_id": str(row.membership_id),
        "start": row.start_date.isoformat(), "end": row.end_date.isoformat(),
    })  # fmt: skip


def cancel(actor: Actor, request_id: uuid.UUID, reason: str) -> None:
    """The requester withdraws a pending request, or cancels approved leave that has not started; HR (approve at
    A) cancels any approved leave. Approved leave is reversed in the ledger and capacity returns (N-13)."""
    row = LeaveRequest.objects.select_for_update().select_related("leave_type").filter(id=request_id).first()
    if row is None:
        raise Problem("not_found")
    own = row.membership_id == actor.membership_id
    hr = "A" in actor.scopes(APPROVE)
    if not own and not hr:
        _readable_person(actor, row.membership_id)
        raise Problem("policy.forbidden")
    if row.status not in ("pending", "approved"):
        raise Problem("state.invalid_transition", "Only pending or approved leave can be cancelled.")
    if row.status == "approved" and own and not hr and row.start_date <= clock.now().date():
        raise Problem("state.invalid_transition", "Leave that has started is cancelled by HR.")
    if row.status == "approved" and not reason.strip():
        raise invalid(("reason", "required"))
    if row.status == "pending":
        approvals.cancel(REQUEST_TYPE, row.id)
    else:
        for entry in LeaveLedgerEntry.objects.filter(request=row, kind="usage"):
            LeaveLedgerEntry(membership_id=row.membership_id, leave_type_id=entry.leave_type_id, year=entry.year,
                             kind="reversal", units=-entry.units, request=row, created_by_id=actor.membership_id,
                             note=f"cancelled: {reason.strip()[:200]}").save(force_insert=True)  # fmt: skip
            carry_forward(row.membership_id, entry.leave_type, entry.year)
    row.status, row.cancelled_by_id, row.cancel_reason = "cancelled", actor.membership_id, reason.strip()[:500]
    row.version += 1
    row.save()
    audit.record("people.leave.cancelled", "leave_request", row.id, {"reason": row.cancel_reason},
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("people.leave_cancelled", {"request_id": str(row.id), "membership_id": str(row.membership_id)})


def adjust(actor: Actor, membership_id: uuid.UUID, data: Mapping[str, Any]) -> list[BalanceView]:
    """HR corrects a balance with a reasoned entry (never by editing the ledger)."""
    if "A" not in actor.scopes(APPROVE):
        # Adjustments are organization-wide only (HR): for narrower approvers nobody is within adjustment reach.
        raise Problem("not_found")
    _readable_person(actor, membership_id)
    if membership_id == actor.membership_id:
        raise Problem("policy.sod_violation", "You cannot adjust your own balance.", extra={"rule": "SOD-1"})
    try:
        type_id = uuid.UUID(str(data.get("leave_type_id")))
    except ValueError:
        raise invalid(("leave_type_id", "invalid_choice")) from None
    leave_type = LeaveType.objects.filter(id=type_id, needs_balance=True, deducts_from__isnull=True).first()
    if leave_type is None:
        raise invalid(("leave_type_id", "invalid_choice"))
    try:
        units = Decimal(str(data["units"]))
        year = int(data["year"])
    except (KeyError, InvalidOperation, ValueError, TypeError):
        raise invalid(("units", "invalid")) from None
    note = str(data.get("note") or "").strip()[:300]
    if units == 0 or units % Decimal("0.5") or abs(units) > 400 or not note:
        raise invalid(("units" if units == 0 or units % Decimal("0.5") or abs(units) > 400 else "note", "invalid"))
    LeaveLedgerEntry(membership_id=membership_id, leave_type=leave_type, year=year, kind="adjustment", units=units,
                     note=note, created_by_id=actor.membership_id).save(force_insert=True)  # fmt: skip
    carry_forward(membership_id, leave_type, year)
    audit.record("people.leave.adjusted", "leave_type", leave_type.id,
                 {"membership_id": str(membership_id), "year": year, "units": str(units), "note": note},
                 actor_id=actor.identity_id)  # fmt: skip
    return balances(actor, membership_id, year)


# reading ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class RequestView:
    id: uuid.UUID
    membership_id: uuid.UUID
    person: str
    leave_type_id: uuid.UUID
    type_name_en: str
    type_name_ar: str
    start_date: date
    end_date: date
    start_half: bool
    end_half: bool
    units: Decimal
    status: str
    reason: str | None  # None when masked (health data without HLTH)
    created_at: datetime
    can_cancel: bool
    approval_id: uuid.UUID | None


def _views(actor: Actor, rows: list[LeaveRequest]) -> list[RequestView]:
    people = directory.members([r.membership_id for r in rows])
    approval_ids = {}
    for r in rows:
        found = approvals.history(REQUEST_TYPE, r.id)
        approval_ids[r.id] = found[0].id if found else None
    today = clock.now().date()
    hr = "A" in actor.scopes(APPROVE)
    out = []
    for r in rows:
        own = r.membership_id == actor.membership_id
        masked = r.leave_type.sensitive and not own and "HLTH" not in actor.classes
        future = r.start_date > today
        can_cancel = (r.status == "pending" and own) or (r.status == "approved" and (hr or (own and future)))
        out.append(RequestView(
            r.id, r.membership_id, people[r.membership_id].name if r.membership_id in people else "",
            r.leave_type_id, r.leave_type.name_en, r.leave_type.name_ar, r.start_date, r.end_date, r.start_half,
            r.end_half, r.units, r.status, None if masked else r.reason, r.created_at, can_cancel,
            approval_ids[r.id],
        ))  # fmt: skip
    return out


def my_requests(actor: Actor) -> list[RequestView]:
    rows = list(LeaveRequest.objects.filter(membership_id=actor.membership_id).select_related("leave_type")
                .order_by("-start_date")[:200])  # fmt: skip
    return _views(actor, rows)


def team_requests(actor: Actor, *, start: date | None = None, end: date | None = None) -> list[RequestView]:
    """Leave of the people this actor may approve or administer (who is off), pending and approved."""
    people = EmployeeProfile.objects.filter(scope_filter(actor, APPROVE, EmployeeProfile)).values("membership_id")
    rows = LeaveRequest.objects.filter(membership_id__in=people, status__in=("pending", "approved")).exclude(
        membership_id=actor.membership_id
    )
    if start:
        rows = rows.filter(end_date__gte=start)
    if end:
        rows = rows.filter(start_date__lte=end)
    return _views(actor, list(rows.select_related("leave_type").order_by("start_date")[:300]))


def get_request(actor: Actor, request_id: uuid.UUID) -> RequestView:
    row = LeaveRequest.objects.select_related("leave_type").filter(id=request_id).first()
    if row is None:
        raise Problem("not_found")
    if row.membership_id != actor.membership_id:
        in_scope = EmployeeProfile.objects.filter(scope_filter(actor, APPROVE, EmployeeProfile),
                                                  membership_id=row.membership_id).exists()  # fmt: skip
        if not in_scope and not any(approvals.can_see(actor, r.id) for r in approvals.history(REQUEST_TYPE, row.id)):
            raise Problem("not_found")  # neither in the reader's scope nor a participant in its approval
    return _views(actor, [row])[0]


# capacity (N-12) -------------------------------------------------------------------------------------------------


def leave_days(membership_id: uuid.UUID, start: date, end: date) -> dict[date, str]:
    """Approved leave on each day of a period: "full" or "half" (for timesheets and schedules to show, N-12)."""
    days: dict[date, str] = {}
    rows = LeaveRequest.objects.filter(membership_id=membership_id, status="approved", start_date__lte=end,
                                       end_date__gte=start)  # fmt: skip
    for r in rows:
        day = max(r.start_date, start)
        while day <= min(r.end_date, end):
            half = (day == r.start_date and r.start_half) or (day == r.end_date and r.end_half)
            days[day] = "half" if half and days.get(day) != "full" else "full"
            day += timedelta(days=1)
    return days


def covered_minutes(rows: Iterable[LeaveRequest], start: date, end: date, minutes: Callable[[date, date], int]) -> int:
    """Working minutes inside [start, end] covered by these requests (half days count half a day); `minutes` is the
    person's working time between two days."""
    total_minutes = 0
    for r in rows:
        first, last = max(r.start_date, start), min(r.end_date, end)
        if last < first:
            continue
        covered = minutes(first, last)
        if r.start_half and start <= r.start_date <= end:
            covered -= minutes(r.start_date, r.start_date) // 2
        if r.end_half and start <= r.end_date <= end and r.end_date != r.start_date:
            covered -= minutes(r.end_date, r.end_date) // 2
        total_minutes += max(covered, 0)
    return total_minutes


def leave_minutes(membership_id: uuid.UUID, start: date, end: date, capacity_percent: int,
                  legal_entity_id: uuid.UUID | None) -> int:  # fmt: skip
    """Working minutes inside [start, end] covered by approved leave. Capacity drops by this much; nothing else
    (utilisation, performance) reads leave (N-12)."""
    rows = LeaveRequest.objects.filter(membership_id=membership_id, status="approved", start_date__lte=end,
                                       end_date__gte=start)  # fmt: skip
    return covered_minutes(
        rows, start, end, lambda a, b: calendar.capacity_minutes(a, b, capacity_percent, legal_entity_id)
    )
