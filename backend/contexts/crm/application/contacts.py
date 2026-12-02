"""Contact use cases (FR-CRM-01; rule L-1, contacts part: e-mail and phone are unique in the organization)."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from kernel import audit, clock, outbox
from kernel.pagination import InvalidCursor, keyset_page
from kernel.problems import Problem

from ..domain.normalize import search_key
from ..domain.records import CONTACT_FIELDS, ContactData, clean_contact
from ..infrastructure.models import Company, Contact
from ..policies import MANAGE, READ
from . import settings
from .common import check_version, duplicates, invalid, plain, save_unique
from .companies import UNSET, Name


@dataclass(frozen=True)
class CompanyRef:
    id: uuid.UUID
    name: Name


@dataclass(frozen=True)
class ContactView:
    id: uuid.UUID
    company: CompanyRef
    name: str
    job_title: str
    email: str
    phone: str
    preferred_channel: str
    notes: str
    custom: dict[str, Any]
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


def _annotated(actor: Actor) -> Any:
    return (
        Contact.objects.filter(scope_filter(actor, READ, Contact))
        .select_related("company")
        .annotate(can_edit=can_annotation(actor, MANAGE, Contact))
    )


def _view(c: Contact) -> ContactView:
    return ContactView(
        id=c.id,
        company=CompanyRef(c.company.id, Name(c.company.name_en, c.company.name_ar)),
        name=c.name,
        job_title=c.job_title,
        email=c.email,
        phone=c.phone,
        preferred_channel=c.preferred_channel,
        notes=c.notes,
        custom=dict(c.custom),
        version=c.version,
        created_at=c.created_at,
        updated_at=c.updated_at,
        can_edit=bool(getattr(c, "can_edit", False)),
    )


def filtered(actor: Actor, *, q: str = "", company_id: uuid.UUID | None = None) -> Any:
    queryset = _annotated(actor)
    if company_id is not None:
        queryset = queryset.filter(company_id=company_id)
    if q.strip():
        queryset = queryset.filter(search_text__contains=search_key(q))
    return queryset


def list_contacts(
    actor: Actor, *, q: str = "", company_id: uuid.UUID | None = None, cursor: str | None = None, limit: int = 50
) -> tuple[list[ContactView], str | None]:
    try:
        page = keyset_page(filtered(actor, q=q, company_id=company_id), cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return [_view(c) for c in page.items], page.next_cursor


def get_contact(actor: Actor, contact_id: uuid.UUID) -> ContactView:
    contact = _annotated(actor).filter(id=contact_id).first()
    if contact is None:
        raise Problem("not_found")
    return _view(contact)


def _manageable_company(actor: Actor, company_id: uuid.UUID) -> Company:
    company = Company.objects.filter(scope_filter(actor, READ, Company), id=company_id).first()
    if company is None:
        raise Problem("not_found")
    if not can(actor, MANAGE, company):
        raise Problem("policy.forbidden")
    return company


def _apply(contact: Contact, data: ContactData) -> None:
    for name in (*CONTACT_FIELDS, "phone_key", "search_text"):
        setattr(contact, name, getattr(data, name))


def create_contact(
    actor: Actor, company_id: uuid.UUID, fields: Mapping[str, object], custom: Mapping[str, Any] | None = None
) -> ContactView:
    company = _manageable_company(actor, company_id)
    data, errors = clean_contact(fields)
    if errors or data is None:
        raise invalid(errors)
    if conflict := duplicates(actor, Contact, data.duplicate_keys()):
        raise conflict
    now = clock.now()
    contact = Contact(company=company, created_by_id=actor.membership_id, created_at=now, updated_at=now)
    _apply(contact, data)
    contact.custom = settings.custom_values("contacts", {}, custom)
    save_unique(contact, force_insert=True)
    audit.record(
        "crm.contact.created",
        "contact",
        contact.id,
        plain({"company_id": company.id, **{f: getattr(contact, f) for f in CONTACT_FIELDS}}),
        actor_id=actor.identity_id,
    )
    outbox.emit("crm.contact_created", {"contact_id": str(contact.id), "company_id": str(company.id)})
    return get_contact(actor, contact.id)


def update_contact(
    actor: Actor,
    contact_id: uuid.UUID,
    changes: Mapping[str, object],
    *,
    expected_version: int | None,
    company_id: uuid.UUID | None = UNSET,
    custom: Mapping[str, Any] | None = None,
) -> ContactView:
    contact = Contact.objects.select_for_update().filter(scope_filter(actor, READ, Contact), id=contact_id).first()
    if contact is None:
        raise Problem("not_found")
    if not can(actor, MANAGE, contact):
        raise Problem("policy.forbidden")
    check_version(contact.version, expected_version)
    before: dict[str, Any] = {f: getattr(contact, f) for f in CONTACT_FIELDS} | {"company_id": contact.company_id}
    data, errors = clean_contact({f: before[f] for f in CONTACT_FIELDS} | dict(changes))
    if errors or data is None:
        raise invalid(errors)
    if company_id is not UNSET and company_id is not None and company_id != contact.company_id:
        contact.company = _manageable_company(actor, company_id)  # moving needs both companies in scope
    if conflict := duplicates(actor, Contact, data.duplicate_keys(), exclude=contact.id):
        raise conflict
    _apply(contact, data)
    if custom is not None:
        new_custom = settings.custom_values("contacts", contact.custom, custom)
        if new_custom != contact.custom:
            before["custom"], contact.custom = contact.custom, new_custom
    after = {f: getattr(contact, f) for f in CONTACT_FIELDS} | {"company_id": contact.company_id}
    if "custom" in before:
        after["custom"] = contact.custom
    diff = {f: [before[f], after[f]] for f in before if before[f] != after[f]}
    if not diff:
        return get_contact(actor, contact.id)
    contact.version += 1
    contact.updated_at = clock.now()
    save_unique(contact)
    audit.record("crm.contact.updated", "contact", contact.id, plain(diff), actor_id=actor.identity_id)
    outbox.emit("crm.contact_updated", {"contact_id": str(contact.id), "fields": sorted(diff)})
    return get_contact(actor, contact.id)
