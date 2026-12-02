"""CSV import and export of companies and contacts (rule N-22: imports are all-or-nothing with per-row errors).

An import runs in two stages inside the request's transaction:
1. every row is validated (fields, owners, duplicates against the organization and within the file);
2. the rows are inserted in a savepoint, and the result is checked against the caller's scope (L-2).
A validation run ("validate") and any error roll the savepoint back, so nothing is saved unless every row passes.
Both modes therefore give exactly the same answer.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.db import IntegrityError, models, transaction

from contexts.iam import directory
from contexts.iam.policy import Actor, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..domain.csv_format import Sheet, SheetError, read_sheet, write_sheet
from ..domain.normalize import company_name_key
from ..domain.records import COMPANY_FIELDS, CONTACT_FIELDS, clean_company, clean_contact
from ..infrastructure.models import Company, Contact
from ..policies import EXPORT, MANAGE, REASSIGN
from . import companies as company_queries
from . import contacts as contact_queries
from .companies import assignable, default_assignment

MAX_EXPORT_ROWS = 10_000


@dataclass
class ImportReport:
    entity: str
    rows: int = 0
    created: int = 0
    committed: bool = False
    ignored_columns: list[str] = field(default_factory=list)
    errors: list[SheetError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _file_problems(entity: str, sheet: Sheet) -> ImportReport | None:
    if sheet.errors:
        return ImportReport(entity, rows=len(sheet.rows), ignored_columns=sheet.ignored_columns, errors=sheet.errors)
    return None


def _check_duplicates(
    model: type[models.Model],
    planned: list[tuple[int, dict[str, tuple[str, str]]]],
    errors: list[SheetError],
) -> None:
    """Duplicates within the file and against the organization, one query per key column."""
    seen: dict[tuple[str, str], int] = {}
    wanted: dict[str, set[str]] = {}
    for number, keys in planned:
        for input_field, (column, value) in keys.items():
            if (column, value) in seen:
                errors.append(SheetError(number, input_field, "duplicate_in_file"))
            else:
                seen[(column, value)] = number
            wanted.setdefault(column, set()).add(value)
    taken: set[tuple[str, str]] = set()
    for column, values in wanted.items():
        taken |= {
            (column, v)
            for v in model._default_manager.filter(**{f"{column}__in": values}).values_list(column, flat=True)
        }
    for number, keys in planned:
        for input_field, (column, value) in keys.items():
            if (column, value) in taken:
                errors.append(SheetError(number, input_field, "duplicate"))


def _insert_all_or_nothing(
    actor: Actor,
    report: ImportReport,
    model: type[models.Model],
    objects: list[tuple[int, models.Model]],
    commit: bool,
    out_of_scope_field: str,
    permission: str = MANAGE,
) -> None:
    savepoint = transaction.savepoint()
    try:
        model._default_manager.bulk_create([o for _, o in objects])
    except IntegrityError:
        transaction.savepoint_rollback(savepoint)
        raise Problem("conflict.duplicate", "A record was created by someone else during the import.") from None
    ids = [o.pk for _, o in objects]
    allowed = set(
        model._default_manager.filter(scope_filter(actor, permission, model), pk__in=ids).values_list("pk", flat=True)
    )
    report.errors += [SheetError(n, out_of_scope_field, "out_of_scope") for n, o in objects if o.pk not in allowed]
    if report.errors or not commit:
        transaction.savepoint_rollback(savepoint)
        return
    transaction.savepoint_commit(savepoint)
    report.created, report.committed = len(objects), True


def import_companies(actor: Actor, text: str, *, commit: bool) -> ImportReport:
    sheet = read_sheet("companies", text)
    if failed := _file_problems("companies", sheet):
        return failed
    report = ImportReport("companies", rows=len(sheet.rows), ignored_columns=sheet.ignored_columns)
    people = directory.active_staff_by_email(
        [r.get("owner_email", "") for _, r in sheet.rows] + [r.get("account_manager_email", "") for _, r in sheet.rows]
    )
    default_owner, default_manager = default_assignment(actor)
    can_reassign, allowed = bool(actor.scopes(REASSIGN)), assignable(actor)
    homes = org.home_units([default_owner, *people.values()])
    now = clock.now()
    planned: list[tuple[int, dict[str, tuple[str, str]]]] = []
    objects: list[tuple[int, models.Model]] = []
    for number, row in sheet.rows:
        data, errors = clean_company(row)
        report.errors += [SheetError(number, e.field, e.code) for e in errors]
        owner_id, manager_id = default_owner, default_manager
        for column in ("owner_email", "account_manager_email"):
            email = row.get(column, "").strip().lower()
            if email and email not in people:
                report.errors.append(SheetError(number, column, "unknown_member"))
            elif email:
                owner_id, manager_id = (
                    (people[email], manager_id) if column == "owner_email" else (owner_id, people[email])
                )
        # Naming another owner or account manager is a reassignment (ADR-0029): it needs crm.reassign, and the
        # owner must be someone the importer may assign records to.
        for column, changed in (
            ("owner_email", owner_id != default_owner),
            ("account_manager_email", manager_id != default_manager),
        ):
            if changed and not can_reassign:
                report.errors.append(SheetError(number, column, "not_allowed"))
        if owner_id != default_owner and can_reassign and not allowed.allows(owner_id):
            report.errors.append(SheetError(number, "owner_email", "out_of_scope"))
        if data is None:
            continue
        planned.append((number, data.duplicate_keys()))
        company = Company(
            owner_id=owner_id, account_manager_id=manager_id, owning_unit_id=homes.get(owner_id),
            created_by_id=actor.membership_id, created_at=now, updated_at=now,
        )  # fmt: skip
        for name in (*COMPANY_FIELDS, "domain", "name_en_key", "name_ar_key", "search_text"):
            setattr(company, name, getattr(data, name))
        objects.append((number, company))
    _check_duplicates(Company, planned, report.errors)
    if not report.errors:
        _insert_all_or_nothing(actor, report, Company, objects, commit, "owner_email")
    report.errors.sort(key=lambda e: (e.row, e.field))
    if report.committed:
        audit.record(
            "crm.companies.imported", "company", "import", {"created": report.created}, actor_id=actor.identity_id
        )
        outbox.emit("crm.companies_imported", {"count": report.created})
    return report


def _companies_by_reference(actor: Actor, references: Iterable[str]) -> dict[str, list[Company]]:
    """Companies the caller can manage, by id or by name (English or Arabic, normalized)."""
    ids, keys = set(), set()
    for ref in references:
        try:
            ids.add(uuid.UUID(ref.strip()))
        except ValueError:
            keys.add(company_name_key(ref))
    found = Company.objects.filter(scope_filter(actor, MANAGE, Company)).filter(
        models.Q(id__in=ids) | models.Q(name_en_key__in=keys) | models.Q(name_ar_key__in=keys)
    )
    index: dict[str, list[Company]] = {}
    for company in found:
        for key in {str(company.id), company.name_en_key, company.name_ar_key} - {""}:
            index.setdefault(key, []).append(company)
    return index


def import_contacts(actor: Actor, text: str, *, commit: bool) -> ImportReport:
    sheet = read_sheet("contacts", text)
    if failed := _file_problems("contacts", sheet):
        return failed
    report = ImportReport("contacts", rows=len(sheet.rows), ignored_columns=sheet.ignored_columns)
    index = _companies_by_reference(actor, [r.get("company", "") for _, r in sheet.rows])
    now = clock.now()
    planned: list[tuple[int, dict[str, tuple[str, str]]]] = []
    objects: list[tuple[int, models.Model]] = []
    for number, row in sheet.rows:
        reference = row.get("company", "").strip()
        matches: list[Company] = []
        if not reference:
            report.errors.append(SheetError(number, "company", "required"))
        else:
            try:
                matches = index.get(str(uuid.UUID(reference)), [])
            except ValueError:
                matches = index.get(company_name_key(reference), [])
            if not matches:
                report.errors.append(SheetError(number, "company", "unknown_company"))
            elif len(matches) > 1:
                report.errors.append(SheetError(number, "company", "ambiguous_company"))
        data, errors = clean_contact(row)
        report.errors += [SheetError(number, e.field, e.code) for e in errors]
        if data is None or len(matches) != 1:
            continue
        planned.append((number, data.duplicate_keys()))
        contact = Contact(company=matches[0], created_by_id=actor.membership_id, created_at=now, updated_at=now)
        for name in (*CONTACT_FIELDS, "phone_key", "search_text"):
            setattr(contact, name, getattr(data, name))
        objects.append((number, contact))
    _check_duplicates(Contact, planned, report.errors)
    if not report.errors:
        _insert_all_or_nothing(actor, report, Contact, objects, commit, "company")
    report.errors.sort(key=lambda e: (e.row, e.field))
    if report.committed:
        audit.record(
            "crm.contacts.imported", "contact", "import", {"created": report.created}, actor_id=actor.identity_id
        )
        outbox.emit("crm.contacts_imported", {"count": report.created})
    return report


def import_template(entity: str, language: str) -> str:
    """An empty sheet with the column headers in the user's language (what the importer reads back)."""
    return write_sheet(entity, [], language)


# export ------------------------------------------------------------------------------------------------------------


def _limited(queryset: Any) -> list[Any]:
    rows = list(queryset.order_by("-id")[: MAX_EXPORT_ROWS + 1])
    if len(rows) > MAX_EXPORT_ROWS:
        raise Problem(
            "validation.invalid",
            f"More than {MAX_EXPORT_ROWS} records. Narrow the search or filter.",
            errors=[{"field": "filter", "code": "too_many_rows"}],
        )
    return rows


def export_companies(actor: Actor, *, q: str, lifecycle: str, language: str) -> tuple[str, int]:
    queryset = company_queries.filtered(actor, q=q, lifecycle=lifecycle)
    rows: list[Company] = _limited(queryset.filter(scope_filter(actor, EXPORT, Company)))
    people = directory.members([c.owner_id for c in rows] + [c.account_manager_id for c in rows])

    def email(member_id: uuid.UUID | None) -> str:
        return people[member_id].email if member_id in people else ""

    records = [
        {f: getattr(c, f) for f in COMPANY_FIELDS}
        | {"owner_email": email(c.owner_id), "account_manager_email": email(c.account_manager_id)}
        for c in rows
    ]
    audit.record(
        "crm.companies.exported", "company", "export", {"count": len(rows), "q": q, "lifecycle": lifecycle},
        actor_id=actor.identity_id,
    )  # fmt: skip
    return write_sheet("companies", records, language), len(rows)


def export_contacts(actor: Actor, *, q: str, company_id: uuid.UUID | None, language: str) -> tuple[str, int]:
    queryset = contact_queries.filtered(actor, q=q, company_id=company_id)
    rows: list[Contact] = _limited(queryset.filter(scope_filter(actor, EXPORT, Contact)))

    def company_name(c: Company) -> str:
        first, second = (c.name_ar, c.name_en) if language == "ar" else (c.name_en, c.name_ar)
        return first or second

    records = [{f: getattr(c, f) for f in CONTACT_FIELDS} | {"company": company_name(c.company)} for c in rows]
    audit.record(
        "crm.contacts.exported", "contact", "export",
        {"count": len(rows), "q": q, "company_id": str(company_id) if company_id else ""},
        actor_id=actor.identity_id,
    )  # fmt: skip
    return write_sheet("contacts", records, language), len(rows)


__all__ = [
    "ImportReport",
    "export_companies",
    "export_contacts",
    "import_companies",
    "import_contacts",
    "import_template",
]


# leads (FR-CRM-05) -------------------------------------------------------------------------------------------------


def import_leads(actor: Actor, text: str, *, commit: bool) -> ImportReport:
    """All-or-nothing (N-22), with the same rules as the screens: L-1 duplicates (in the file and the organization),
    owners only within the importer's reach (L-2), a known source, an explicit currency."""
    from ..domain.money import to_minor
    from ..domain.normalize import search_key
    from ..domain.pipeline import clean_lead
    from ..infrastructure.models import Lead, LeadSource
    from ..policies import PIPELINE_MANAGE
    from . import settings

    settings.ensure_defaults()
    sheet = read_sheet("leads", text)
    if failed := _file_problems("leads", sheet):
        return failed
    report = ImportReport("leads", rows=len(sheet.rows), ignored_columns=sheet.ignored_columns)
    people = directory.active_staff_by_email([r.get("owner_email", "") for _, r in sheet.rows])
    sources = {
        search_key(name): s.id
        for s in LeadSource.objects.filter(archived_at__isnull=True)
        for name in (s.name_en, s.name_ar)
        if name
    }
    default_owner, _ = default_assignment(actor)
    can_reassign, allowed = bool(actor.scopes(REASSIGN)), assignable(actor)
    homes = org.home_units([default_owner, *people.values()])
    now = clock.now()
    planned: list[tuple[int, dict[str, tuple[str, str]]]] = []
    objects: list[tuple[int, models.Model]] = []
    for number, row in sheet.rows:
        fields: dict[str, object] = {k: row.get(k, "") for k in (
            "name", "company_name", "contact_name", "email", "phone", "industry", "priority", "notes",
            "next_followup",
        )}  # fmt: skip
        currency = row.get("currency", "").strip().upper()
        fields["currency"] = currency
        if not currency:
            report.errors.append(SheetError(number, "currency", "required"))
        try:
            fields["value_minor"] = to_minor(row.get("value", "") or "0", currency or "EGP")
        except ValueError:
            report.errors.append(SheetError(number, "value", "invalid_amount"))
            fields["value_minor"] = 0
        data, errors = clean_lead(fields)
        report.errors += [SheetError(number, e.field, e.code) for e in errors if e.field != "currency" or currency]
        status = row.get("status", "") or "new"
        if status not in ("new", "contacted", "qualified", "disqualified"):
            report.errors.append(SheetError(number, "status", "invalid_choice"))
        source_id = None
        if row.get("source"):
            source_id = sources.get(search_key(row["source"]))
            if source_id is None:
                report.errors.append(SheetError(number, "source", "unknown_source"))
        owner_id = default_owner
        email = row.get("owner_email", "").strip().lower()
        if email and email not in people:
            report.errors.append(SheetError(number, "owner_email", "unknown_member"))
        elif email:
            owner_id = people[email]
        if owner_id != default_owner and not can_reassign:
            report.errors.append(SheetError(number, "owner_email", "not_allowed"))
        elif owner_id != default_owner and not allowed.allows(owner_id):
            report.errors.append(SheetError(number, "owner_email", "out_of_scope"))
        if data is None:
            continue
        planned.append((number, data.duplicate_keys()))
        lead = Lead(
            name=data.name, company_name=data.company_name, contact_name=data.contact_name, email=data.email,
            phone=data.phone, phone_key=data.phone_key, industry=data.industry, priority=data.priority,
            value_minor=data.value_minor, currency=data.currency, next_followup=data.next_followup, notes=data.notes,
            search_text=data.search_text, status=status, source_id=source_id, owner_id=owner_id,
            owning_unit_id=homes.get(owner_id), created_by_id=actor.membership_id, created_at=now, updated_at=now,
        )  # fmt: skip
        objects.append((number, lead))
    _check_duplicates(Lead, planned, report.errors)
    if not report.errors:
        _insert_all_or_nothing(actor, report, Lead, objects, commit, "owner_email", PIPELINE_MANAGE)
    report.errors.sort(key=lambda e: (e.row, e.field))
    if report.committed:
        audit.record("crm.leads.imported", "lead", "import", {"created": report.created}, actor_id=actor.identity_id)
        outbox.emit("crm.leads_imported", {"count": report.created})
    return report


def export_leads(actor: Actor, *, q: str, status: str, language: str) -> tuple[str, int]:
    from ..domain.money import to_major
    from ..infrastructure.models import Lead
    from . import leads as lead_queries

    queryset = lead_queries.filtered(actor, q=q, status=status).filter(scope_filter(actor, EXPORT, Lead))
    rows: list[Lead] = _limited(queryset)
    people = directory.members(lead.owner_id for lead in rows)

    def source(lead: Lead) -> str:
        if lead.source is None:
            return ""
        first, second = (
            (lead.source.name_ar, lead.source.name_en)
            if language == "ar"
            else (lead.source.name_en, lead.source.name_ar)
        )
        return str(first or second)

    records = [
        {
            "name": lead.name, "company_name": lead.company_name, "contact_name": lead.contact_name,
            "email": lead.email, "phone": lead.phone, "industry": lead.industry, "source": source(lead),
            "priority": lead.priority, "status": lead.status, "value": to_major(lead.value_minor, lead.currency),
            "currency": lead.currency, "next_followup": lead.next_followup.isoformat() if lead.next_followup else "",
            "owner_email": people[lead.owner_id].email if lead.owner_id in people else "", "notes": lead.notes,
        }
        for lead in rows
    ]  # fmt: skip
    audit.record("crm.leads.exported", "lead", "export", {"count": len(rows), "q": q, "status": status},
                 actor_id=actor.identity_id)  # fmt: skip
    return write_sheet("leads", records, language), len(rows)


def export_opportunities(
    actor: Actor, *, q: str, pipeline_id: uuid.UUID | None, outcome: str, language: str
) -> tuple[str, int]:
    from ..domain.money import to_major
    from ..infrastructure.models import Opportunity
    from . import opportunities as opportunity_queries

    queryset = opportunity_queries.filtered(actor, q=q, pipeline_id=pipeline_id, outcome=outcome)
    rows: list[Opportunity] = _limited(
        queryset.filter(scope_filter(actor, EXPORT, Opportunity)).select_related("pipeline")
    )
    people = directory.members(o.owner_id for o in rows)

    def name(en: str, ar: str) -> str:
        first, second = (ar, en) if language == "ar" else (en, ar)
        return first or second

    records = [
        {
            "name": o.name, "company": name(o.company.name_en, o.company.name_ar),
            "pipeline": name(o.pipeline.name_en, o.pipeline.name_ar), "stage": name(o.stage.name_en, o.stage.name_ar),
            "outcome": o.stage.outcome, "probability": str(o.probability), "value": to_major(o.value_minor, o.currency),
            "currency": o.currency, "expected_close": o.expected_close.isoformat() if o.expected_close else "",
            "actual_close": o.actual_close.isoformat() if o.actual_close else "", "lost_reason": o.lost_reason,
            "owner_email": people[o.owner_id].email if o.owner_id in people else "",
        }
        for o in rows
    ]  # fmt: skip
    audit.record(
        "crm.opportunities.exported", "opportunity", "export", {"count": len(rows), "q": q, "outcome": outcome},
        actor_id=actor.identity_id,
    )  # fmt: skip
    return write_sheet("opportunities", records, language), len(rows)
