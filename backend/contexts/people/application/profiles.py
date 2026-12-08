"""Employee profiles (FR-PPL-01; ST-AUTHZ-05). One profile per active staff member, created on first use.

Reads are scoped (people.profiles) and masked: `PERS` fields are absent from the view unless the reader holds the
class. Identity numbers are stored encrypted (ADR-0031) and decrypted only for a `PERS` reader, which is audited.
Audit records name the fields that changed, never personal values.
"""

import re
import uuid
from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from django.db import IntegrityError, transaction

from contexts.iam import directory
from contexts.iam.policy import Actor, can, scope_filter, visible_fields
from contexts.org.application import queries as org
from kernel import audit, clock, fieldcrypt
from kernel.problems import Problem

from ..domain.reporting import ReportingError, check_manager
from ..infrastructure.models import (
    EMPLOYMENT_TYPES,
    WORK_MODES,
    EmployeeProfile,
    Position,
    ProfileSkill,
    Seniority,
    Skill,
)
from ..policies import PERSONAL_FIELDS, PROFILES_MANAGE, PROFILES_READ, SKILLS_MANAGE
from . import calendar
from .taxonomy import invalid

RESOURCE = "employee_profile"
IDENTITY = re.compile(r"^[A-Z0-9]{5,20}$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
WORK_FIELDS = ("employee_number", "employment_type", "work_mode", "start_date", "end_date", "capacity_percent",
               "work_phone")  # fmt: skip


def ensure_profiles() -> None:
    """A profile row for every active staff member (idempotent; safe under concurrency)."""
    staff = directory.all_active_staff()
    existing = set(EmployeeProfile.objects.filter(membership_id__in=staff).values_list("membership_id", flat=True))
    missing = staff - existing
    if missing:
        EmployeeProfile.objects.bulk_create([EmployeeProfile(membership_id=m) for m in missing], ignore_conflicts=True)


def _readable(actor: Actor) -> Any:
    ensure_profiles()
    return EmployeeProfile.objects.filter(scope_filter(actor, PROFILES_READ, EmployeeProfile)).filter(
        membership_id__in=directory.all_active_staff()
    )


def _context(organization_id: uuid.UUID, field: str, profile_id: uuid.UUID) -> str:
    return f"{organization_id}:{RESOURCE}:{profile_id}:{field}"


# directory ---------------------------------------------------------------------------------------------------------


def list_people(actor: Actor, *, q: str = "", unit_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
    rows = list(_readable(actor).select_related("position", "seniority"))
    members = directory.members([r.membership_id for r in rows] + [r.manager_id for r in rows])
    homes = org.home_units([r.membership_id for r in rows])
    units = org.unit_refs(homes.values())
    if unit_id:
        wanted = org.subtree_of(unit_id)
        rows = [r for r in rows if homes.get(r.membership_id) in wanted]
    needle = q.strip().lower()
    out = []
    for r in rows:
        person = members.get(r.membership_id)
        if person is None:
            continue
        if needle and needle not in f"{person.name} {person.email} {r.employee_number}".lower():
            continue
        unit = units.get(homes[r.membership_id]) if r.membership_id in homes else None
        manager = members.get(r.manager_id) if r.manager_id else None
        out.append({
            "membership_id": r.membership_id, "name": person.name, "email": person.email,
            "employee_number": r.employee_number,
            "position": _named(r.position), "seniority": _named(r.seniority),
            "unit": {"id": unit.id, "name_en": unit.name_en, "name_ar": unit.name_ar} if unit else None,
            "manager_name": manager.name if manager else "", "employment_type": r.employment_type,
        })  # fmt: skip
    return sorted(out, key=lambda p: p["name"].lower())


def _named(row: Any) -> dict[str, Any] | None:
    return {"id": row.id, "name_en": row.name_en, "name_ar": row.name_ar} if row is not None else None


# one profile -------------------------------------------------------------------------------------------------------


def _profile(actor: Actor, membership_id: uuid.UUID, *, lock: bool = False) -> EmployeeProfile:
    rows = _readable(actor).select_related("position", "seniority")
    if lock:
        rows = rows.select_for_update(of=("self",))
    profile: EmployeeProfile | None = rows.filter(membership_id=membership_id).first()
    if profile is None:
        raise Problem("not_found")
    return profile


def get_profile(actor: Actor, membership_id: uuid.UUID) -> dict[str, Any]:
    """The profile as this reader may see it: personal fields only with `PERS` (omitted otherwise)."""
    profile = _profile(actor, membership_id)
    person = directory.members([profile.membership_id, profile.manager_id])
    home = org.home_units([profile.membership_id]).get(profile.membership_id)
    unit = org.unit_refs([home]).get(home) if home else None
    skills = list(ProfileSkill.objects.filter(profile=profile).select_related("skill"))
    assessors = directory.members([s.assessed_by_id for s in skills])
    view: dict[str, Any] = {
        "membership_id": profile.membership_id,
        "name": person[profile.membership_id].name if profile.membership_id in person else "",
        "email": person[profile.membership_id].email if profile.membership_id in person else "",
        "position": _named(profile.position), "seniority": _named(profile.seniority),
        "manager": ({"id": profile.manager_id, "name": person[profile.manager_id].name}
                    if profile.manager_id in person else None),
        "unit": {"id": unit.id, "name_en": unit.name_en, "name_ar": unit.name_ar} if unit else None,
        **{f: getattr(profile, f) for f in WORK_FIELDS},
        "legal_entity_id": profile.legal_entity_id,
        "skills": [
            {"skill_id": s.skill_id, "name_en": s.skill.name_en, "name_ar": s.skill.name_ar, "level": s.level,
             "assessed_by": assessors[s.assessed_by_id].name if s.assessed_by_id in assessors else "",
             "assessed_at": s.assessed_at}
            for s in sorted(skills, key=lambda s: (s.skill.name_en, s.skill.name_ar))
        ],
        "version": profile.version,
        "can_edit": can(actor, PROFILES_MANAGE, profile),
        "can_assess": can(actor, SKILLS_MANAGE, profile) and profile.membership_id != actor.membership_id,
    }  # fmt: skip
    personal = visible_fields(actor, RESOURCE, PERSONAL_FIELDS)
    view["personal_visible"] = bool(personal)
    if personal:
        for name in ("birth_date", "personal_email", "personal_phone", "address", "emergency_contact_name",
                     "emergency_contact_phone"):  # fmt: skip
            view[name] = getattr(profile, name)
        view["national_id"] = _reveal(profile, "national_id", profile.national_id_encrypted)
        view["passport_number"] = _reveal(profile, "passport_number", profile.passport_encrypted)
        if profile.national_id_encrypted or profile.passport_encrypted:
            audit.record("people.profile.identity_viewed", RESOURCE, profile.id, {}, actor_id=actor.identity_id)
    return view


def _reveal(profile: EmployeeProfile, field: str, token: str) -> str:
    if not token:
        return ""
    return fieldcrypt.decrypt(token, _context(profile.organization_id, field, profile.id))


def _date(data: Mapping[str, Any], name: str) -> date | None:
    value = data.get(name)
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise invalid((name, "invalid_date")) from None


def update_profile(
    actor: Actor, membership_id: uuid.UUID, data: Mapping[str, Any], *, lock: int | None
) -> dict[str, Any]:
    profile = _profile(actor, membership_id, lock=True)
    if not can(actor, PROFILES_MANAGE, profile):
        raise Problem("policy.forbidden")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != profile.version:
        raise Problem("conflict.version_mismatch", extra={"current_version": profile.version})
    sent_personal = [f for f in PERSONAL_FIELDS if f in data]
    if sent_personal and set(sent_personal) - set(visible_fields(actor, RESOURCE, sent_personal)):
        raise Problem("policy.class_required")  # writing PERS needs the class, like reading it
    changed: list[str] = []
    errors: list[tuple[str, str]] = []

    def assign(name: str, value: Any) -> None:
        if getattr(profile, name) != value:
            setattr(profile, name, value)
            changed.append(name)

    if "employee_number" in data:
        assign("employee_number", str(data["employee_number"] or "").strip()[:40])
    for name, allowed in (("employment_type", EMPLOYMENT_TYPES), ("work_mode", WORK_MODES)):
        if name in data:
            if data[name] not in allowed:
                errors.append((name, "invalid_choice"))
            else:
                assign(name, data[name])
    for name in ("start_date", "end_date"):
        if name in data:
            assign(name, _date(data, name))
    if profile.start_date and profile.end_date and profile.end_date < profile.start_date:
        errors.append(("end_date", "ends_before_start"))
    if "capacity_percent" in data:
        try:
            percent = int(data["capacity_percent"])
        except (TypeError, ValueError):
            percent = -1
        if not 0 <= percent <= 100:
            errors.append(("capacity_percent", "invalid"))
        else:
            assign("capacity_percent", percent)
    if "work_phone" in data:
        assign("work_phone", str(data["work_phone"] or "").strip()[:40])
    if "legal_entity_id" in data:
        entity = data["legal_entity_id"]
        if entity:
            from contexts.finance.application import setup as finance

            try:
                entity = finance.active_entity(uuid.UUID(str(entity))).id
            except Problem:
                errors.append(("legal_entity_id", "invalid_choice"))
                entity = profile.legal_entity_id
        assign("legal_entity_id", entity or None)
    for name, model in (("position_id", Position), ("seniority_id", Seniority)):
        if name in data:
            value = data[name]
            if value and not model.objects.filter(id=value, archived_at__isnull=True).exists():
                errors.append((name, "invalid_choice"))
            else:
                assign(name, uuid.UUID(str(value)) if value else None)
    if "manager_id" in data:
        manager = uuid.UUID(str(data["manager_id"])) if data["manager_id"] else None
        if manager and manager not in directory.active_staff([manager]):
            errors.append(("manager_id", "invalid_member"))
        else:
            managers = dict(EmployeeProfile.objects.values_list("membership_id", "manager_id"))
            try:
                check_manager(profile.membership_id, manager, managers)
            except ReportingError as exc:
                errors.append(("manager_id", str(exc)))
            else:
                assign("manager_id", manager)
    _personal(profile, data, assign, errors)
    if errors:
        raise invalid(*errors)
    if changed:
        profile.version += 1
        profile.updated_at = clock.now()
        try:
            with transaction.atomic():
                profile.save()
        except IntegrityError as exc:
            field = "national_id" if "national_id" in str(exc) else "employee_number"
            raise Problem("conflict.duplicate", errors=[{"field": field, "code": "duplicate"}]) from None
        # Field names only: personal values never enter the audit log.
        logical = {"national_id_encrypted": "national_id", "national_id_index": "national_id",
                   "passport_encrypted": "passport_number"}  # fmt: skip
        audit.record("people.profile.updated", RESOURCE, profile.id,
                     {"fields": sorted({logical.get(f, f) for f in changed})}, actor_id=actor.identity_id)  # fmt: skip
    return get_profile(actor, membership_id)


def _personal(profile: EmployeeProfile, data: Mapping[str, Any], assign: Any, errors: list[tuple[str, str]]) -> None:
    if "birth_date" in data:
        born = _date(data, "birth_date")
        if born and not date(1900, 1, 1) <= born <= clock.now().date():
            errors.append(("birth_date", "invalid_date"))
        else:
            assign("birth_date", born)
    if "personal_email" in data:
        email = str(data["personal_email"] or "").strip().lower()[:254]
        if email and not EMAIL.match(email):
            errors.append(("personal_email", "invalid_email"))
        else:
            assign("personal_email", email)
    for name, limit in (("personal_phone", 40), ("address", 2000), ("emergency_contact_name", 200),
                        ("emergency_contact_phone", 40)):  # fmt: skip
        if name in data:
            assign(name, str(data[name] or "").strip()[:limit])
    for name, column in (("national_id", "national_id_encrypted"), ("passport_number", "passport_encrypted")):
        if name not in data:
            continue
        raw = str(data[name] or "")
        if not raw.strip():
            assign(column, "")
            if name == "national_id":
                assign("national_id_index", "")
            continue
        value = fieldcrypt.normalize(raw)
        if not IDENTITY.match(value):
            errors.append((name, "invalid_identity_number"))
            continue
        context = _context(profile.organization_id, name, profile.id)
        current = getattr(profile, column)
        if current and fieldcrypt.decrypt(current, context) == value:
            continue  # unchanged: keep the stored ciphertext
        assign(column, fieldcrypt.encrypt(value, context))
        if name == "national_id":
            # The index is per organization and field (not per row), so duplicates are found across profiles.
            assign("national_id_index", fieldcrypt.blind_index(value, f"{profile.organization_id}:national_id"))


# skills ------------------------------------------------------------------------------------------------------------


def set_skills(actor: Actor, membership_id: uuid.UUID, levels: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Replace the assessed skills. The assessor is never the person assessed; skills not sent become unassessed."""
    profile = _profile(actor, membership_id, lock=True)
    if not can(actor, SKILLS_MANAGE, profile):
        raise Problem("policy.forbidden")
    if profile.membership_id == actor.membership_id:
        raise Problem("policy.sod_violation", "You cannot assess your own skills.", extra={"rule": "SOD-1"})
    try:
        wanted = {uuid.UUID(str(item["skill_id"])): int(item["level"]) for item in levels}
    except (KeyError, TypeError, ValueError):
        raise invalid(("skills", "invalid")) from None
    if len(wanted) != len(levels) or any(not 1 <= lvl <= 5 for lvl in wanted.values()):
        raise invalid(("skills", "invalid"))
    if Skill.objects.filter(id__in=wanted, archived_at__isnull=True).count() != len(wanted):
        raise invalid(("skills", "unknown_skill"))
    current = {s.skill_id: s for s in ProfileSkill.objects.filter(profile=profile)}
    for skill_id, stale in current.items():
        if skill_id not in wanted:
            stale.delete()
    now = clock.now()
    for skill_id, level in wanted.items():
        row = current.get(skill_id)
        if row is None:
            ProfileSkill(profile=profile, skill_id=skill_id, level=level, assessed_by_id=actor.membership_id,
                         assessed_at=now).save(force_insert=True)  # fmt: skip
        elif row.level != level:
            row.level, row.assessed_by_id, row.assessed_at = level, actor.membership_id, now
            row.save()
    audit.record("people.skills.assessed", RESOURCE, profile.id,
                 {"skills": {str(k): v for k, v in wanted.items()}}, actor_id=actor.identity_id)  # fmt: skip
    return get_profile(actor, membership_id)


# capacity ----------------------------------------------------------------------------------------------------------


def entity_of(profile: EmployeeProfile) -> uuid.UUID | None:
    """The legal entity whose holidays apply: the profile's, else the organization's default (if any)."""
    return profile.legal_entity_id or default_entity()


def default_entity() -> uuid.UUID | None:
    from contexts.finance.application import setup as finance

    try:
        return finance.active_entity(None).id
    except Problem:
        return None


def capacity(actor: Actor, membership_id: uuid.UUID, start: date, end: date) -> dict[str, Any]:
    """Working minutes of a person in a period under the calendar in force each day (N-21), with their legal
    entity's holidays, cut by employment dates, minus approved leave (N-12: leave lowers capacity, nothing else)."""
    if end < start:
        raise invalid(("to", "ends_before_start"))
    return _capacity(_profile(actor, membership_id), start, end)


def capacity_of(membership_id: uuid.UUID, start: date, end: date) -> dict[str, Any]:
    """The same figures for other contexts (resourcing), which check access to the person themselves. A person
    without a profile has the organization's full work week."""
    if end < start:
        raise invalid(("to", "ends_before_start"))
    ensure_profiles()
    profile = EmployeeProfile.objects.filter(membership_id=membership_id).first()
    if profile is None:
        minutes = calendar.capacity_minutes(start, end)
        return {"membership_id": membership_id, "from": start, "to": end, "minutes": minutes, "leave_minutes": 0,
                "capacity_percent": 100}  # fmt: skip
    return _capacity(profile, start, end)


def legal_entity_of(membership_id: uuid.UUID) -> uuid.UUID | None:
    """The legal entity whose holidays apply to a person."""
    profile = EmployeeProfile.objects.filter(membership_id=membership_id).first()
    return entity_of(profile) if profile is not None else None


def _capacity(profile: EmployeeProfile, start: date, end: date) -> dict[str, Any]:
    from . import leave

    entity = entity_of(profile)
    first = max(start, profile.start_date) if profile.start_date else start
    last = min(end, profile.end_date) if profile.end_date else end
    if last < first:
        minutes = leave_minutes = 0
    else:
        minutes = calendar.capacity_minutes(first, last, profile.capacity_percent, entity)
        leave_minutes = leave.leave_minutes(profile.membership_id, first, last, profile.capacity_percent, entity)
    return {"membership_id": profile.membership_id, "from": start, "to": end,
            "minutes": max(minutes - leave_minutes, 0), "leave_minutes": leave_minutes,
            "capacity_percent": profile.capacity_percent}  # fmt: skip


def headcount(actor: Actor) -> int:
    """Active staff whose profiles one may read (the HR home)."""
    return int(_readable(actor).count())
