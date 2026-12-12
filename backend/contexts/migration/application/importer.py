"""Importing an organization from the legacy platform (FR-MIG-01, N-24; ADR-0051; MIGRATION_STRATEGY §3).

The migration toolkit (docs/migration/tools) copies the legacy database, transforms it into the interchange format
and validates it. This reads that output and loads it into a new organization, in one transaction:

1. Checks before anything is written: the format version, every file's SHA-256 against the manifest, all 25 checks
   of the validator passed, the review queue signed off, the organization new, its people within the plan's seats.
2. Loads the organization, its legal entity and work week, its people (identities, memberships and roles), the
   organization tree, the skill, position and seniority catalogues, profiles, pay, leave types, requests and
   balances, and holidays; then the CRM and commercial records (part 5b); then delivery and time (part 5c); then
   invoices, payments and billing schedules (part 5d). Each goes through its context's legacy loader, keeping the
   interchange's ids.
3. Keeps aside, as they were, every record Northstar has nowhere for yet and the legacy archives (restricted ones
   encrypted), and records which legacy row each record came from.
4. Reconciles again against the database. Any difference rolls the whole import back.
"""

import json
import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from django.db import transaction

from contexts.billing.application import legacy as billing_legacy
from contexts.commercial.application import legacy as commercial_legacy
from contexts.crm.application import legacy as crm_legacy
from contexts.delivery.application import legacy as delivery_legacy
from contexts.finance.application import legacy as finance_legacy
from contexts.iam import legacy as iam_legacy
from contexts.org.application import legacy as org_legacy
from contexts.people.application import legacy as people_legacy
from contexts.resourcing.application import legacy as time_legacy
from contexts.subscription.application import entitlements
from contexts.tenancy import services as tenancy
from kernel import audit, fieldcrypt
from kernel.ids import uuid7
from kernel.tenancy import tenant_context

from ..domain import interchange as ic
from ..domain.interchange import InterchangeError
from ..infrastructure.models import ExternalId, HeldRecord, LegacyImport
from . import money as money_part
from . import sales as sales_part
from . import work as work_part
from .reading import Interchange
from .reading import date_or_none as _date
from .reading import note as _note
from .reading import uuid_or_none as _uuid

Row = Mapping[str, Any]
Aside = crm_legacy.Aside | commercial_legacy.Aside | delivery_legacy.Aside | time_legacy.Aside | billing_legacy.Aside


@dataclass
class Outcome:
    organization_id: uuid.UUID
    name: str
    dry_run: bool
    counts: dict[str, int] = field(default_factory=dict)
    held: dict[str, int] = field(default_factory=dict)
    reconciliation: list[dict[str, Any]] = field(default_factory=list)
    review: list[dict[str, Any]] = field(default_factory=list)

    @property
    def reconciled(self) -> bool:
        return all(r["status"] == "PASS" for r in self.reconciliation)


class ReconciliationFailed(InterchangeError):
    def __init__(self, outcome: Outcome) -> None:
        failed = [r["item"] for r in outcome.reconciliation if r["status"] != "PASS"]
        super().__init__(f"post-load reconciliation failed, nothing was imported: {failed}")
        self.outcome = outcome


class _DryRun(Exception):
    def __init__(self, outcome: Outcome) -> None:
        self.outcome = outcome


# mapping -------------------------------------------------------------------------------------------------------------


@dataclass
class Plan:
    """What the interchange becomes in Northstar, before anything is written."""

    name: str
    entity: dict[str, Any]
    people: list[iam_legacy.Person]
    owner: uuid.UUID
    units: list[org_legacy.Unit]
    placements: list[tuple[uuid.UUID, uuid.UUID]]
    leaders: list[tuple[uuid.UUID, uuid.UUID]]
    records: people_legacy.Records
    held: list[tuple[str, Row]]
    review: list[dict[str, Any]]
    derived: dict[str, int]
    sales: sales_part.SalesPlan
    work: work_part.WorkPlan
    money: money_part.MoneyPlan


def plan(src: Interchange, *, country: str = "") -> Plan:
    review: list[dict[str, Any]] = []
    held: list[tuple[str, Row]] = []
    [organization] = src.entity("iam.organizations") or [{}]
    name = str(organization.get("name") or "Legacy organization")[:200]

    [legal] = src.entity("iam.legal_entities") or [{}]
    entity_country = country or str(legal.get("country") or "")
    if not entity_country:
        raise InterchangeError("the legal entity's country is unknown: pass --country")
    prefix = ic.prefix_for(name)
    entity = {
        "id": _uuid(legal.get("id")) or uuid7(), "name_en": str(legal.get("legal_name_en") or name),
        "name_ar": str(legal.get("legal_name_ar") or ""), "country": entity_country,
        "currency": str(legal.get("base_currency") or organization.get("default_currency") or ""), "prefix": prefix,
        "tax_registration": str(legal.get("tax_registration") or ""),
    }  # fmt: skip
    _note(
        review, "iam.legal_entities", "confirm", f"document numbers start with {prefix}; change it in Settings, Finance"
    )

    # people: identities, memberships, roles ------------------------------------------------------------------------
    emails = {str(r["id"]): str(r["email"]) for r in src.entity("iam.identities")}
    profiles = ic.by_id(src.entity("people.employee_profiles"))
    roles: dict[str, list[Row]] = defaultdict(list)
    for r in src.entity("iam.membership_roles"):
        roles[str(r["membership_id"])].append(r)
    member_of_profile: dict[str, uuid.UUID] = {}
    people: list[iam_legacy.Person] = []
    active: set[uuid.UUID] = set()
    owner: uuid.UUID | None = None
    for m in src.entity("iam.memberships"):
        membership_id = uuid.UUID(str(m["id"]))
        profile = profiles.get(str(m.get("employee_profile_id") or ""), {})
        left = m.get("status") == "deactivated" or ic.PROFILE_STATUSES.get(str(profile.get("status"))) == "left"
        keys = []
        for role in roles[str(m["id"])]:
            template = str(role["role_template"])
            if template == ic.TEAM_ACCESS:
                continue
            if template not in ic.ROLES:
                raise InterchangeError(f"no Northstar role for the legacy role template {template!r}")
            keys.append(ic.ROLES[template])
        classes = sorted({c for g in roles[str(m["id"])] for c in g.get("sensitive_classes") or []} & ic.CLASSES)
        if str(m.get("identity_id")) not in emails:
            raise InterchangeError(f"membership {membership_id}: its identity is missing")
        full_name = str(profile.get("full_name_en") or "")
        email = emails[str(m["identity_id"])]
        people.append(iam_legacy.Person(membership_id, email, full_name, left, tuple(keys), tuple(classes)))
        if profile:
            member_of_profile[str(profile["id"])] = membership_id
        if not left:
            active.add(membership_id)
            if owner is None and "owner" in keys:
                owner = membership_id
    if owner is None:
        raise InterchangeError("no current legacy owner: the organization needs an Owner who can sign in")

    # the organization tree ----------------------------------------------------------------------------------------
    units: list[org_legacy.Unit] = []
    departments = {str(d["id"]) for d in src.entity("people.departments")}
    for d in src.entity("people.departments"):
        sales = "sales" in str(d["name_en"] or "").lower()
        if sales:
            _note(
                review, "people.departments", "confirm", f"{d['name_en']!r} imported as the Sales Department", d["id"]
            )
        units.append(org_legacy.Unit(uuid.UUID(str(d["id"])), str(d["name_en"] or ""), str(d.get("name_ar") or ""),
                                     None, "sales" if sales else ""))  # fmt: skip
    teams = src.entity("people.teams")
    for t in teams:
        parent = str(t.get("department_id") or "")
        if parent not in departments:
            _note(
                review, "people.teams", "confirm", f"team {t['name_en']!r} has no department: imported as one", t["id"]
            )
        units.append(org_legacy.Unit(uuid.UUID(str(t["id"])), str(t["name_en"] or ""), str(t.get("name_ar") or ""),
                                     uuid.UUID(parent) if parent in departments else None))  # fmt: skip
    unit_ids = {u.id for u in units}
    team_department = {str(t["id"]): _uuid(t.get("department_id")) for t in teams}

    def current(profile_id: Any) -> uuid.UUID | None:
        member = member_of_profile.get(str(profile_id or ""))
        return member if member in active else None

    placements: list[tuple[uuid.UUID, uuid.UUID]] = []
    for p in profiles.values():
        member, unit = current(p["id"]), _uuid(p.get("team_id")) or _uuid(p.get("department_id"))
        if member is not None and unit is not None and unit in unit_ids:
            placements.append((unit, member))
    leaders: list[tuple[uuid.UUID, uuid.UUID]] = []
    for t in teams:
        if (lead := current(t.get("team_lead_id"))) is not None:
            leaders.append((uuid.UUID(str(t["id"])), lead))
        if (manager := current(t.get("manager_id"))) is not None:
            leaders.append((team_department[str(t["id"])] or uuid.UUID(str(t["id"])), manager))
    for holder, grants in roles.items():
        member = uuid.UUID(holder)
        for grant in grants:
            target, template = _uuid(grant.get("scope_target_id")), str(grant["role_template"])
            leading = template == ic.TEAM_ACCESS or ic.ROLES.get(template) in ic.LEADING_ROLES
            if leading and target is not None and target in unit_ids and member in active:
                leaders.append((target, member))

    # profiles, pay, skills ------------------------------------------------------------------------------------------
    phones = {str(d["employee_profile_id"]): str(d.get("phone") or "") for d in src.entity("people.personal_details")}
    for d in src.entity("people.personal_details"):
        if d.get("certifications"):
            held.append(("people.personal_details", d))
    modes: Counter[str] = Counter()
    profile_rows = []
    for p in profiles.values():
        kind = ic.EMPLOYMENT_TYPES.get(str(p.get("employment_type") or "").strip().lower())
        if kind is None:
            _note(review, "people.employee_profiles", "confirm",
                  f"employment type {p.get('employment_type')!r} imported as full time", p["id"])  # fmt: skip
        raw_mode = str(p.get("work_mode") or "office").lower()
        mode = ic.WORK_MODES.get(raw_mode, "office")
        if raw_mode != mode:
            modes[raw_mode] += 1
        profile_rows.append(people_legacy.ProfileIn(
            uuid.UUID(str(p["id"])), member_of_profile[str(p["id"])], str(p.get("employee_number") or ""),
            _uuid(p.get("position_id")), _uuid(p.get("seniority_id")),
            member_of_profile.get(str(p.get("manager_id") or "")), kind or "full_time", mode,
            _date(p.get("start_date")), phones.get(str(p["id"]), ""),
        ))  # fmt: skip
    if numbers := sum(1 for p in profiles.values() if phones.get(str(p["id"]))):
        detail = f"{numbers} legacy phone numbers imported as personal phones: move work numbers to the work phone"
        _note(review, "people.personal_details", "confirm", detail)
    for raw_mode, n in sorted(modes.items()):
        mode = ic.WORK_MODES.get(raw_mode, "office")
        _note(review, "people.employee_profiles", "confirm", f"{n} with work mode {raw_mode!r} imported as {mode}")
    pay = [
        people_legacy.PayIn(
            uuid.UUID(str(c["id"])), member_of_profile[str(c["employee_profile_id"])], int(c["amount_minor"]),
            str(c["currency"]), str(c.get("period") or "monthly"), _date(c["effective_from"]) or date.today(),
            f"{people_legacy.NOTE}: {c.get('source_note') or ''}".rstrip(": "),
        )
        for c in src.entity("people.compensation_records")
    ]  # fmt: skip
    assessed, unassessed = [], 0
    for a in src.entity("people.skill_assessments"):
        level = a.get("level")
        if isinstance(level, int | float) and 1 <= level <= 5 and str(a.get("employee_profile_id")) in profiles:
            assessed.append(people_legacy.SkillIn(
                uuid.UUID(str(a["id"])), uuid.UUID(str(a["employee_profile_id"])), str(a["skill"]), int(level),
                _date(a.get("assessed_at")),
            ))  # fmt: skip
        else:
            held.append(("people.skill_assessments", a))
            unassessed += 1
    if unassessed:
        detail = f"{unassessed} skills declared on legacy profiles without a level are kept aside for assessment"
        _note(review, "people.skill_assessments", "assess", detail)
    position_skills: dict[str, list[str]] = defaultdict(list)
    for ps in src.entity("people.position_skills"):
        position_skills[str(ps["position_id"])].append(str(ps["skill"]))
    positions = [
        people_legacy.PositionIn(uuid.UUID(str(p["id"])), str(p.get("title_en") or ""),
                                 tuple(position_skills[str(p["id"])]))
        for p in src.entity("people.positions")
    ]  # fmt: skip
    ranked = sorted(src.entity("people.seniorities"), key=lambda s: (s.get("target_factor") or 0, str(s["name_en"])))
    seniorities = [people_legacy.SeniorityIn(uuid.UUID(str(s["id"])), str(s["name_en"]), i + 1)
                   for i, s in enumerate(ranked)]  # fmt: skip

    # policies, leave, holidays ----------------------------------------------------------------------------------------
    policies = {str(p["kind"]): p for p in src.entity("tenancy.policies")}
    work_week = None
    if (w := policies.get("work_week")) is not None:
        value = w["value"]
        work_week = people_legacy.WorkWeekIn(_date(w["effective_from"]) or date.today(),
                                             tuple(sorted(int(d) for d in value["workdays_python_weekday"])),
                                             int(value["hours_per_day"]) * 60)  # fmt: skip
    for kind, p in policies.items():
        if kind not in ("work_week", "leave"):
            held.append(("tenancy.policies", p))
            _note(
                review, "tenancy.policies", "configure", f"the legacy {kind} policy is kept aside: set it in Settings"
            )
    counts = ic.LEAVE_COUNTS.get(str((policies.get("leave") or {}).get("value", {}).get("count_mode")), "working")
    types = src.entity("people.leave_types")
    entitlement_types = {str(e["leave_type_id"]) for e in src.entity("people.leave_ledger_entries")
                         if e["kind"] == "entitlement"}  # fmt: skip
    deducting = [str(t["id"]) for t in types if t.get("deducts_balance")]
    balance_type = next(iter(sorted(entitlement_types)), None) or (deducting[0] if deducting else None)
    taken: set[str] = set()
    leave_types, loaded_types = [], set()
    for t in types:
        if t.get("unit") != "days":
            held.append(("people.leave_types", t))
            detail = f"{t['name_en']!r} is counted in {t.get('unit')}: Northstar counts leave in days; kept aside"
            _note(review, "people.leave_types", "configure", detail, t["id"])
            continue
        unpaid = float(t.get("unpaid_fraction") or 0)
        if 0 < unpaid < 1:
            _note(review, "people.leave_types", "confirm", f"{t['name_en']!r} is {unpaid:.0%} unpaid: imported as paid",
                  t["id"])  # fmt: skip
        is_balance = str(t["id"]) == balance_type
        leave_types.append(people_legacy.LeaveTypeIn(
            uuid.UUID(str(t["id"])), ic.code_for(str(t["name_en"]), taken), str(t["name_en"]), unpaid < 1,
            bool(t.get("deducts_balance")), uuid.UUID(balance_type) if t.get("deducts_balance") and not is_balance
            and balance_type else None, counts, "sick" in str(t["name_en"]).lower(),
        ))  # fmt: skip
        loaded_types.add(str(t["id"]))
    if leave_types:
        detail = "imported leave types have no yearly policy: set next year's entitlement in Settings, People"
        _note(review, "people.leave_types", "configure", detail)
    leave, loaded_requests, pending = [], set(), 0
    for r in src.entity("people.leave_requests"):
        status = ic.LEAVE_STATUSES.get(str(r.get("status")))
        member = member_of_profile.get(str(r["employee_profile_id"]))
        if status in ("approved", "rejected") and str(r["leave_type_id"]) in loaded_types and member and r["units"]:
            leave.append(people_legacy.LeaveIn(
                uuid.UUID(str(r["id"])), member, uuid.UUID(str(r["leave_type_id"])), _date(r["start_date"]),  # type: ignore[arg-type]
                _date(r["end_date"]), Decimal(str(r["units"])), status, str(r.get("reason") or ""),  # type: ignore[arg-type]
            ))  # fmt: skip
            loaded_requests.add(str(r["id"]))
        else:
            held.append(("people.leave_requests", r))
            pending += status == "pending"
    if pending:
        _note(review, "people.leave_requests", "ask_again",
              f"{pending} pending leave requests are kept aside: their people ask again in Northstar")  # fmt: skip
    ledger = []
    for e in src.entity("people.leave_ledger_entries"):
        member = member_of_profile.get(str(e["employee_profile_id"]))
        if member is None or balance_type is None:
            raise InterchangeError(f"leave ledger entry {e['id']}: no person or no balance type")
        request = str(e.get("leave_request_id") or "")
        ledger.append(people_legacy.LedgerIn(
            uuid.UUID(str(e["id"])), member, uuid.UUID(balance_type), int(e["year"]), ic.LEDGER_KINDS[str(e["kind"])],
            Decimal(str(e["days"])), uuid.UUID(request) if request in loaded_requests else None,
        ))  # fmt: skip
    holidays = [people_legacy.HolidayIn(uuid.UUID(str(h["id"])), _date(h["day"]), str(h["name_en"]))  # type: ignore[arg-type]
                for h in src.entity("people.holidays")]  # fmt: skip

    records = people_legacy.Records(
        positions=tuple(positions), seniorities=tuple(seniorities), profiles=tuple(profile_rows), pay=tuple(pay),
        assessed=tuple(assessed), work_week=work_week, leave_types=tuple(leave_types), leave=tuple(leave),
        ledger=tuple(ledger), holidays=tuple(holidays),
    )  # fmt: skip
    for other in src.entities():
        if other not in ic.HANDLED:
            held.extend((other, r) for r in src.entity(other))
    for table in src.archives():
        held.extend((f"archive:{table}", r) for r in src.rows(f"archive/{table}.ndjson"))
    derived = {"leave request days (Northstar counts them from each request's dates)":
               len(src.entity("people.leave_request_days"))}  # fmt: skip
    sales_plan = sales_part.plan_sales(
        src, by=owner, member_of_profile=member_of_profile, unit_ids=unit_ids,
        timezone=str(organization.get("timezone") or ""),
        migration_date=date.fromisoformat(src.manifest.migration_date), legal_entity_id=uuid.UUID(str(entity["id"])),
        review=review,
    )  # fmt: skip
    work_plan = work_part.plan_work(
        src, by=owner, member_of_profile=member_of_profile, unit_ids=unit_ids,
        migration_date=date.fromisoformat(src.manifest.migration_date), review=review,
    )  # fmt: skip
    money_plan = money_part.plan_money(src, legal_entity_id=uuid.UUID(str(entity["id"])), review=review)
    return Plan(name, entity, people, owner, units, placements, leaders, records, held, review, derived, sales_plan,
                work_plan, money_plan)  # fmt: skip


# loading -------------------------------------------------------------------------------------------------------------


def _hold(organization_id: uuid.UUID, held: list[tuple[str, Row]]) -> None:
    rows = []
    for entity, record in held:
        row_id = uuid7()
        text = json.dumps(record, sort_keys=True, default=str)
        secret = ic.restricted(entity, record)
        legacy = record.get("legacy") or {}
        archived = entity.startswith("archive:")
        rows.append(HeldRecord(
            id=row_id, entity=entity, record_id=None if archived else _uuid(record.get("id")),
            legacy_table=str(legacy.get("table") or (entity.removeprefix("archive:") if archived else ""))[:80],
            legacy_id=str(legacy.get("id") or (record.get("id") if archived else "") or "")[:120],
            restricted=secret,
            payload=fieldcrypt.encrypt(text, f"{organization_id}:migration_heldrecord:{row_id}:payload") if secret
            else text,
        ))  # fmt: skip
    HeldRecord.objects.bulk_create(rows, batch_size=1000)


def _set_aside(
    p: Plan, aside: Sequence[Aside], cleared: Sequence[crm_legacy.Cleared], notes: Iterable[tuple[str, str]]
) -> tuple[list[tuple[str, Row]], list[dict[str, Any]]]:
    """The records to keep aside (the plan's, those the loaders could not load, and what a loaded record has no field
    for) and the review items saying why and what was changed."""
    held_rows = list(p.held)
    review: list[dict[str, Any]] = []
    rows = p.sales.rows | p.work.rows | p.money.rows
    for a in aside:
        held_rows.append((a.entity, rows[(a.entity, a.id)]))
        if a.entity == "commercial.proposals":
            held_rows.extend(("commercial.proposal_lines", li) for li in p.sales.lines_of.get(a.id, []))
        _note(review, a.entity, "kept_aside", f"kept aside: {a.reason}", a.id)
    out = {a.id for a in aside}
    held_rows.extend((entity, row) for entity, row in p.work.details if uuid.UUID(str(row["id"])) not in out)
    for c in cleared:
        why = "is held by another record" if c.reason == "duplicate" else "is not valid"
        _note(review, c.entity, "confirm", f"{c.field} {c.value!r} {why}: left empty", c.id)
    for context, text in notes:
        _note(review, context, "confirm", text)
    return held_rows, review


def _held_total(entities: Iterable[str], key: str) -> int:
    """A total over records kept aside, read back from the database (none of these is encrypted)."""
    payloads = HeldRecord.objects.filter(entity__in=list(entities), restricted=False).values_list("payload", flat=True)
    return sum(int(json.loads(payload).get(key) or 0) for payload in payloads)


def _held_by(entity: str, amount: str, key: str) -> dict[str, int]:
    """Amounts kept aside, added up by a field of theirs (a currency, an agreement)."""
    out: dict[str, int] = defaultdict(int)
    for payload in HeldRecord.objects.filter(entity=entity, restricted=False).values_list("payload", flat=True):
        record = json.loads(payload)
        out[str(record.get(key) or "")] += int(record.get(amount) or 0)
    return dict(out)


def _added(*parts: Mapping[str, int]) -> dict[str, int]:
    out: Counter[str] = Counter()
    for part in parts:
        out.update(part)
    return dict(sorted((k, v) for k, v in out.items() if v))


def _reconcile(src: Interchange, p: Plan, held_rows: list[tuple[str, Row]], *, merged: int) -> list[dict[str, Any]]:
    after = people_legacy.totals()
    held = Counter(entity for entity, _ in held_rows)
    commercial = commercial_legacy.totals()
    present = crm_legacy.totals() | commercial.counts
    accounted = {e: present.get(e, 0) + held.get(e, 0) for e in ic.ACCOUNTED}
    agreements: Counter[str] = Counter(commercial.agreement_value)
    for entity, row in held_rows:
        if entity == "commercial.agreements":
            currency, value = p.sales.agreement_values[uuid.UUID(str(row["id"]))]
            agreements[currency] += value
    mismatched = sum(total != p.sales.legacy_totals.get(i) for i, total in commercial.proposal_totals.items())
    expected: dict[tuple[uuid.UUID, int], Decimal] = defaultdict(Decimal)
    for e in p.records.ledger:
        expected[(e.membership_id, e.year)] += e.units
    loaded_held = Counter(HeldRecord.objects.values_list("entity", flat=True))
    found = delivery_legacy.present(p.work.ids) | time_legacy.present(p.work.ids)
    work = {e: found.get(e, 0) + loaded_held.get(e, 0) for e in ic.WORK_ACCOUNTED}
    work["resourcing.time_entries"] += merged  # added to another record of the same person, task and day
    found = billing_legacy.present(p.money.ids)
    schedule_ids = p.money.ids.get(commercial_legacy.SCHEDULE, set())
    found[commercial_legacy.SCHEDULE] = commercial_legacy.schedule_present(schedule_ids)
    money = {e: found.get(e, 0) + loaded_held.get(e, 0) for e in ic.MONEY_ACCOUNTED}
    paid, invoiced = billing_legacy.totals()
    items = [
        (ic.PROFILES_ITEM, ic.source_value(src.report, ic.PROFILES_ITEM), after.profiles),
        (ic.LOGINS_ITEM, ic.source_value(src.report, ic.LOGINS_ITEM), iam_legacy.staff_memberships()),
        (ic.PAY_ITEM, ic.source_value(src.report, ic.PAY_ITEM), after.monthly_pay_minor),
        ("leave balance for every person and year (units)",
         {f"{m}:{y}": str(v) for (m, y), v in sorted(expected.items())},
         {f"{m}:{y}": str(v) for (m, y), v in sorted(after.balances.items())}),
        ("records kept aside, by entity", dict(sorted(held.items())), dict(sorted(loaded_held.items()))),
        ("legacy ids recorded", len(src.rows("external_ids.ndjson")), ExternalId.objects.count()),
        ("CRM and commercial records loaded or kept aside, by entity",
         {e: src.manifest.entity_counts.get(e, 0) for e in ic.ACCOUNTED}, accounted),
        (ic.AGREEMENTS_ITEM, ic.source_value(src.report, ic.AGREEMENTS_ITEM), dict(sorted(agreements.items()))),
        ("proposal totals = legacy totals (count of mismatches)", 0, mismatched),
        ("delivery and time records loaded or kept aside, by entity",
         {e: src.manifest.entity_counts.get(e, 0) for e in ic.WORK_ACCOUNTED}, work),
        (ic.TIME_ITEM, ic.source_value(src.report, ic.TIME_ITEM),
         time_legacy.minutes_logged() + _held_total(("resourcing.time_entries",), "minutes")),
        (ic.BUDGETS_ITEM, ic.source_value(src.report, ic.BUDGETS_ITEM),
         _held_total((work_part.BUDGETS, "delivery.projects"), "budget_minor")),
        (ic.MEDIA_ITEM, ic.source_value(src.report, ic.MEDIA_ITEM),
         _held_total((work_part.RESULTS, "results.campaigns"), "media_spend_minor")),
        ("invoices, payments, billing schedules and costs loaded or kept aside, by entity",
         {e: src.manifest.entity_counts.get(e, 0) for e in ic.MONEY_ACCOUNTED}, money),
        (ic.PAYMENTS_ITEM, ic.source_value(src.report, ic.PAYMENTS_ITEM),
         _added(paid, _held_by(billing_legacy.PAYMENTS, "amount_minor", "currency"))),
        (ic.INVOICES_ITEM, ic.source_value(src.report, ic.INVOICES_ITEM),
         _added(invoiced, _held_by(billing_legacy.INVOICES, "total_minor", "currency"))),
        (ic.SCHEDULES_ITEM, ic.source_value(src.report, ic.SCHEDULES_ITEM),
         _added(commercial_legacy.schedule_totals(),
                _held_by(commercial_legacy.SCHEDULE, "amount_minor", "agreement_id"))),
    ]  # fmt: skip
    return [{"item": i, "before": b, "after": a, "status": "PASS" if a == b else "FAIL"} for i, b, a in items]


def _load(src: Interchange, p: Plan, *, signed_off_by: str, seats: int | None) -> Outcome:
    organization_id = src.organization_id
    tenancy.create_organization(p.name, organization_id=organization_id)
    outcome = Outcome(organization_id, p.name, dry_run=False)
    with tenant_context(organization_id):
        if seats is not None:
            entitlements.set_plan({"seats": seats})
        needed = sum(not person.left for person in p.people)
        if needed > entitlements.current().seats:
            raise InterchangeError(f"{needed} current people but the plan has {entitlements.current().seats} seats: "
                                   "pass --seats")  # fmt: skip
        legal_entity = finance_legacy.load_entity(
            p.entity["id"], name_en=p.entity["name_en"], name_ar=p.entity["name_ar"], country=p.entity["country"],
            currency=p.entity["currency"], prefix=p.entity["prefix"], tax_registration=p.entity["tax_registration"],
        )  # fmt: skip
        people = iam_legacy.load(p.people)
        tree = org_legacy.load(p.units, p.placements, p.leaders, by=p.owner)
        counts = {
            "legal_entities": 1, "memberships": people.memberships, "identities_created": people.identities_created,
            "identities_reused": people.identities_reused, "class_grants": people.class_grants, "units": tree.units,
            "placements": tree.placements, "leaders": tree.leaders,
            **people_legacy.load(p.records, by=p.owner, legal_entity_id=legal_entity),
        }  # fmt: skip
        crm = crm_legacy.load(p.sales.crm, by=p.owner)
        commercial_in, commercial_aside = sales_part.commercial_records(p.sales, crm)
        commercial = commercial_legacy.load(commercial_in, by=p.owner)
        crm_legacy.converted(commercial.converted)
        companies = {c.id for c in p.sales.crm.companies} - crm.kept_aside(crm_legacy.COMPANIES)
        delivery = delivery_legacy.load(p.work.delivery, by=p.owner, companies=companies,
                                        migration_date=date.fromisoformat(src.manifest.migration_date))  # fmt: skip
        time = time_legacy.load(p.work.sheets, p.work.entries, by=p.owner, tasks=delivery.tasks,
                                billable=delivery.billable)  # fmt: skip
        money = billing_legacy.load(p.money.invoices, p.money.payments, p.money.allocations, by=p.owner,
                                    companies=companies, agreements=commercial_legacy.numbers())  # fmt: skip
        billed = {a: [(b.invoice_id, b.total_minor) for b in rows] for a, rows in money.billed.items()}
        schedule = commercial_legacy.load_schedule(p.money.schedule, billed=billed)
        counts |= (crm.counts | commercial.counts | delivery.counts | time.counts | money.counts
                   | {"billing_schedule_items": schedule.count})  # fmt: skip
        notes = [*(("crm", t) for t in crm.notes), *(("commercial", t) for t in commercial.notes),
                 *(("delivery", t) for t in delivery.notes), *(("resourcing", t) for t in time.notes),
                 *(("billing", t) for t in money.notes)]  # fmt: skip
        aside: list[Aside] = [*crm.aside, *commercial_aside, *commercial.aside, *p.work.aside, *delivery.aside,
                              *time.aside, *money.aside, *schedule.aside]  # fmt: skip
        held_rows, kept = _set_aside(p, aside, crm.cleared, notes)
        money_part.schedule_notes(schedule.schedules, money.paid, kept)
        _hold(organization_id, held_rows)
        ExternalId.objects.bulk_create(
            [ExternalId(source=str(e.get("source") or "legacy_northstar")[:40], legacy_table=str(e["table"])[:80],
                        legacy_id=str(e["legacy_id"])[:120], entity=str(e["entity"])[:80], record_id=e["id"])
             for e in src.rows("external_ids.ndjson")], batch_size=1000,
        )  # fmt: skip
        held = Counter(entity for entity, _ in held_rows)
        review = [{**r, "source": "interchange"} for r in src.rows("review.ndjson")] + p.review + kept
        outcome.counts, outcome.held, outcome.review = counts, dict(sorted(held.items())), review
        outcome.reconciliation = _reconcile(src, p, held_rows, merged=len(time.merged))
        if not outcome.reconciled:
            raise ReconciliationFailed(outcome)
        record = LegacyImport(
            tenant_slug=src.manifest.tenant_slug, migration_date=date.fromisoformat(src.manifest.migration_date),
            source_sha256=src.manifest.source_sha256, manifest_sha256=src.manifest_sha256,
            signed_off_by=signed_off_by[:300], counts=counts | p.derived, held=outcome.held,
            reconciliation=outcome.reconciliation, review=review,
        )  # fmt: skip
        record.save(force_insert=True)
        audit.record(
            "legacy_import.completed", "legacy_import", record.id,
            {"source_sha256": src.manifest.source_sha256, "signed_off_by": record.signed_off_by, "counts": counts,
             "held": sum(held.values()), "review_items": len(review)},
        )  # fmt: skip
    return outcome


def run(
    root: Path, *, signed_off_by: str, seats: int | None = None, country: str = "", dry_run: bool = False
) -> Outcome:
    """Import one interchange directory into a new organization; with `dry_run`, everything is rolled back."""
    if len(signed_off_by.strip()) < 3:
        raise InterchangeError("the review queue must be signed off (N-24): pass --signed-off-by")
    src = Interchange(root)
    if tenancy.exists(src.organization_id):
        raise InterchangeError(f"organization {src.organization_id} already exists: an import creates a new one")
    try:
        p = plan(src, country=country)
    except InterchangeError:
        raise
    except (KeyError, ValueError, TypeError) as error:
        raise InterchangeError(f"the interchange is inconsistent: {error!r}") from None
    try:
        with transaction.atomic():
            outcome = _load(src, p, signed_off_by=signed_off_by.strip(), seats=seats)
            if dry_run:
                outcome.dry_run = True
                raise _DryRun(outcome)
    except _DryRun as rolled_back:
        return rolled_back.outcome
    return outcome
