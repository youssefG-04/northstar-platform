"""Leads (FR-CRM-02; rules L-1, L-2, L-3)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from kernel import audit, clock, outbox
from kernel.pagination import InvalidCursor, keyset_page
from kernel.problems import Problem

from ..domain.normalize import company_name_key, search_key
from ..domain.pipeline import RuleError, check_lead_status, clean_lead
from ..domain.records import FieldError
from ..infrastructure.models import Activity, Company, Contact, Lead, LeadSource
from ..policies import PIPELINE_MANAGE, PIPELINE_READ, READ
from . import settings
from .common import Member, check_version, duplicates, invalid, members, plain, save_unique
from .companies import UNSET, check_assignment, default_assignment, stamp

LEAD_FIELDS = (
    "name", "company_name", "contact_name", "email", "phone", "industry", "priority", "value_minor", "currency",
    "interested_services", "next_followup", "notes",
)  # fmt: skip


@dataclass(frozen=True)
class SourceRef:
    id: uuid.UUID
    name_en: str
    name_ar: str


@dataclass(frozen=True)
class LeadView:
    id: uuid.UUID
    name: str
    company_name: str
    contact_name: str
    email: str
    phone: str
    industry: str
    source: SourceRef | None
    status: str
    priority: str
    value_minor: int
    currency: str
    interested_services: list[str]
    next_followup: date | None
    notes: str
    custom: dict[str, Any]
    owner: Member | None
    converted_opportunity_id: uuid.UUID | None
    converted_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


def _annotated(actor: Actor) -> Any:
    return (
        Lead.objects.filter(scope_filter(actor, PIPELINE_READ, Lead))
        .select_related("source")
        .annotate(can_edit=can_annotation(actor, PIPELINE_MANAGE, Lead))
    )


def _views(leads: list[Lead]) -> list[LeadView]:
    people = members(lead.owner_id for lead in leads)
    return [
        LeadView(
            id=lead.id, name=lead.name, company_name=lead.company_name, contact_name=lead.contact_name,
            email=lead.email, phone=lead.phone, industry=lead.industry,
            source=SourceRef(lead.source.id, lead.source.name_en, lead.source.name_ar) if lead.source else None,
            status=lead.status, priority=lead.priority, value_minor=lead.value_minor, currency=lead.currency,
            interested_services=list(lead.interested_services), next_followup=lead.next_followup, notes=lead.notes,
            custom=dict(lead.custom), owner=people.get(lead.owner_id),
            converted_opportunity_id=lead.converted_opportunity_id, converted_at=lead.converted_at,
            version=lead.version, created_at=lead.created_at, updated_at=lead.updated_at,
            can_edit=bool(getattr(lead, "can_edit", False)),
        )
        for lead in leads
    ]  # fmt: skip


def filtered(actor: Actor, *, q: str = "", status: str = "", owner_id: uuid.UUID | None = None) -> Any:
    queryset = _annotated(actor)
    if q.strip():
        queryset = queryset.filter(search_text__contains=search_key(q))
    if status:
        queryset = queryset.filter(status=status)
    if owner_id is not None:
        queryset = queryset.filter(owner_id=owner_id)
    return queryset


def list_leads(
    actor: Actor, *, q: str = "", status: str = "", owner_id: uuid.UUID | None = None, cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[LeadView], str | None]:  # fmt: skip
    try:
        page = keyset_page(filtered(actor, q=q, status=status, owner_id=owner_id), cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return _views(page.items), page.next_cursor


def get_lead(actor: Actor, lead_id: uuid.UUID) -> LeadView:
    lead = _annotated(actor).filter(id=lead_id).first()
    if lead is None:
        raise Problem("not_found")
    return _views([lead])[0]


def _source(source_id: object) -> uuid.UUID | None:
    if source_id in (None, ""):
        return None
    try:
        sid = uuid.UUID(str(source_id))
    except ValueError:
        raise invalid([FieldError("source_id", "invalid")]) from None
    if not LeadSource.objects.filter(id=sid, archived_at__isnull=True).exists():
        raise invalid([FieldError("source_id", "invalid_choice")])
    return sid


def _apply(lead: Lead, fields: Mapping[str, object]) -> None:
    data, errors = clean_lead(fields)
    if errors or data is None:
        raise invalid(errors)
    for name in LEAD_FIELDS:
        setattr(lead, name, getattr(data, name))
    lead.phone_key, lead.search_text = data.phone_key, data.search_text


def create_lead(
    actor: Actor, fields: Mapping[str, object], *, owner_id: uuid.UUID | None = None, source_id: object = None,
    custom: Mapping[str, Any] | None = None,
) -> LeadView:  # fmt: skip
    settings.ensure_defaults()
    default_owner, _ = default_assignment(actor)
    owner = owner_id or default_owner
    check_assignment(actor, owner != default_owner, owner, False)
    now = clock.now()
    lead = Lead(owner_id=owner, created_by_id=actor.membership_id, created_at=now, updated_at=now)
    _apply(lead, fields)
    lead.source_id = _source(source_id)
    lead.custom = settings.custom_values("leads", {}, custom)
    data, _ = clean_lead(fields)
    if data is not None and (conflict := duplicates(actor, Lead, data.duplicate_keys(), read=PIPELINE_READ)):
        raise conflict  # L-1
    stamp(lead)
    save_unique(lead, force_insert=True)
    if not can(actor, PIPELINE_MANAGE, lead):
        raise Problem("policy.forbidden", "The owner is outside your teams.")  # L-2
    audit.record("crm.lead.created", "lead", lead.id, plain({f: str(getattr(lead, f)) for f in ("name", "owner_id")}),
                 actor_id=actor.identity_id)  # fmt: skip
    outbox.emit("crm.lead_created", {"lead_id": str(lead.id)})
    return get_lead(actor, lead.id)


def _locked(actor: Actor, lead_id: uuid.UUID) -> Lead:
    lead = (
        Lead.objects.select_for_update(of=("self",))
        .filter(scope_filter(actor, PIPELINE_READ, Lead), id=lead_id)
        .first()
    )
    if lead is None:
        raise Problem("not_found")
    if not can(actor, PIPELINE_MANAGE, lead):
        raise Problem("policy.forbidden")
    return lead


def update_lead(
    actor: Actor, lead_id: uuid.UUID, changes: Mapping[str, object], *, expected_version: int | None,
    owner_id: uuid.UUID | None = UNSET, source_id: object = UNSET, status: str | None = None,
    custom: Mapping[str, Any] | None = None,
) -> LeadView:  # fmt: skip
    lead = _locked(actor, lead_id)
    check_version(lead.version, expected_version)
    if lead.status == "converted":
        raise Problem("state.invalid_transition", "A converted lead is a historical record.")
    before = {f: getattr(lead, f) for f in (*LEAD_FIELDS, "owner_id", "source_id", "status")}
    new_owner = lead.owner_id if owner_id is UNSET or owner_id is None else owner_id
    check_assignment(actor, new_owner != lead.owner_id, new_owner, False)
    _apply(lead, {f: before[f] for f in LEAD_FIELDS} | dict(changes))
    if source_id is not UNSET:
        lead.source_id = _source(source_id)
    if status is not None:
        try:
            check_lead_status(lead.status, status)
        except RuleError as exc:
            raise Problem("state.invalid_transition", str(exc)) from None
        if status == "converted":
            raise Problem("state.invalid_transition", "Use the conversion to convert a lead.")
        lead.status = status
    if custom is not None:
        lead.custom = settings.custom_values("leads", lead.custom, custom)
    data, _ = clean_lead({f: getattr(lead, f) for f in LEAD_FIELDS})
    if data is not None and (
        conflict := duplicates(actor, Lead, data.duplicate_keys(), exclude=lead.id, read=PIPELINE_READ)
    ):
        raise conflict
    if new_owner != lead.owner_id:
        lead.owner_id = new_owner
        stamp(lead)
    after = {f: getattr(lead, f) for f in before}
    diff = {f: [str(before[f]), str(after[f])] for f in before if before[f] != after[f]}
    if not diff and custom is None:
        return get_lead(actor, lead.id)
    lead.version += 1
    lead.updated_at = clock.now()
    save_unique(lead)
    if not can(actor, PIPELINE_MANAGE, lead):
        raise Problem("policy.forbidden", "The owner is outside your teams.")
    audit.record("crm.lead.updated", "lead", lead.id, plain(diff), actor_id=actor.identity_id)
    return get_lead(actor, lead.id)


# conversion (L-3) --------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class ConversionPlan:
    """What a conversion will do, shown to the user before they confirm."""

    company_id: uuid.UUID | None  # an existing company that will be reused
    company_name: str
    contact_id: uuid.UUID | None
    creates_company: bool
    creates_contact: bool


def _matching_company(actor: Actor, lead: Lead) -> Company | None:
    """The existing company with the lead's company name (either language). If one exists but the converter may not
    read it, the conversion is refused without naming it (no disclosure, no duplicate)."""
    if not lead.company_name:
        return None
    key = company_name_key(lead.company_name)
    match = Company.objects.filter(archived_at__isnull=True).filter(name_en_key=key).first() or (
        Company.objects.filter(archived_at__isnull=True, name_ar_key=key).first()
    )
    if match is None:
        return None
    if not can(actor, READ, match):
        raise Problem(
            "conflict.duplicate",
            "A client with this name already exists outside your teams. Ask its owner or your manager.",
            errors=[{"field": "company_name", "code": "duplicate"}],
            extra={"duplicates": [{"field": "company_name"}]},
        )
    return match


def plan_conversion(actor: Actor, lead_id: uuid.UUID) -> ConversionPlan:
    lead = _locked(actor, lead_id)
    company = _matching_company(actor, lead)
    contact = (
        Contact.objects.filter(company=company, email=lead.email).first()
        if company is not None and lead.email
        else None
    )
    return ConversionPlan(
        company_id=company.id if company else None,
        company_name=(company.name_en or company.name_ar) if company else (lead.company_name or lead.name),
        contact_id=contact.id if contact else None,
        creates_company=company is None,
        creates_contact=contact is None and bool(lead.contact_name),
    )


def convert_lead(
    actor: Actor, lead_id: uuid.UUID, *, confirmed: bool, expected_close: date | None = None,
    pipeline_id: uuid.UUID | None = None,
) -> uuid.UUID:  # fmt: skip
    """L-3: confirmed conversion into company, contact and opportunity. Reuses the matching company and contact,
    converts once, and moves the lead's activities to the opportunity. Returns the opportunity id."""
    from . import companies, contacts, opportunities

    if not confirmed:
        raise Problem("state.confirmation_required", "Confirm the conversion.")
    lead = _locked(actor, lead_id)
    if lead.status == "converted":
        raise Problem("state.invalid_transition", "This lead has already been converted.")
    if lead.status == "disqualified":
        raise Problem("state.invalid_transition", "Reopen the lead before converting it.")
    company = _matching_company(actor, lead)
    if company is None:
        view = companies.create_company(
            actor,
            {"name_en": lead.company_name or lead.name, "industry": lead.industry, "email": lead.email,
             "phone": lead.phone},
            owner_id=lead.owner_id,
        )  # fmt: skip
        company_id = view.id
    else:
        company_id = company.id
    contact_id = None
    if lead.email:
        existing = Contact.objects.filter(email=lead.email).first()
        if existing is not None and existing.company_id == company_id:
            contact_id = existing.id
    if contact_id is None and lead.contact_name:
        # A contact's e-mail and phone are unique (L-1): if another contact already uses them, the new contact is
        # created without them rather than failing the whole conversion.
        email_taken = Contact.objects.filter(email=lead.email).exists()
        phone_taken = bool(lead.phone_key) and Contact.objects.filter(phone_key=lead.phone_key).exists()
        contact_fields = {
            "name": lead.contact_name,
            "email": "" if email_taken else lead.email,
            "phone": "" if phone_taken else lead.phone,
        }
        contact_id = contacts.create_contact(actor, company_id, contact_fields).id
    opportunity = opportunities.create_opportunity(
        actor,
        {"name": lead.name, "value_minor": lead.value_minor, "currency": lead.currency,
         "expected_close": expected_close, "services": list(lead.interested_services)},
        company_id=company_id, contact_id=contact_id, pipeline_id=pipeline_id, owner_id=lead.owner_id,
        lead_id=lead.id,
    )  # fmt: skip
    now = clock.now()
    lead.status, lead.converted_opportunity_id, lead.converted_at = "converted", opportunity.id, now
    lead.version += 1
    lead.updated_at = now
    lead.save(update_fields=["status", "converted_opportunity", "converted_at", "version", "updated_at"])
    moved = Activity.objects.filter(lead=lead).update(opportunity_id=opportunity.id, company_id=company_id)
    audit.record(
        "crm.lead.converted", "lead", lead.id,
        plain({"company_id": company_id, "opportunity_id": opportunity.id, "reused_company": company is not None,
               "activities_moved": moved}),
        actor_id=actor.identity_id,
    )  # fmt: skip
    outbox.emit("crm.lead_converted", {"lead_id": str(lead.id), "opportunity_id": str(opportunity.id)})
    return opportunity.id
