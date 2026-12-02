"""Company use cases (FR-CRM-01, proof slice S0.8). Each command runs in the request's tenant transaction."""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db import models

from contexts.iam import directory
from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from kernel import audit, clock, outbox
from kernel.pagination import InvalidCursor, keyset_page
from kernel.problems import Problem

from ..domain.normalize import search_key
from ..domain.records import COMPANY_FIELDS, LIFECYCLES, CompanyData, FieldError, clean_company
from ..infrastructure.models import Company
from ..policies import MANAGE, READ
from .common import Member, check_version, duplicates, invalid, members, plain, save_unique

UNSET: Any = object()


@dataclass(frozen=True)
class Name:
    en: str
    ar: str


@dataclass(frozen=True)
class CompanyView:
    id: uuid.UUID
    name: Name
    lifecycle: str
    industry: str
    website: str
    domain: str
    email: str
    phone: str
    tax_id: str
    notes: str
    owner: Member | None
    account_manager: Member | None
    contacts_count: int
    version: int
    created_at: datetime
    updated_at: datetime
    can_edit: bool


def _annotated(actor: Actor) -> "models.QuerySet[Company]":
    return Company.objects.filter(scope_filter(actor, READ, Company)).annotate(
        can_edit=can_annotation(actor, MANAGE, Company),
        contacts_count=models.Count("contacts", distinct=True),
    )


def _views(companies: list[Company]) -> list[CompanyView]:
    people = members([c.owner_id for c in companies] + [c.account_manager_id for c in companies])
    return [
        CompanyView(
            id=c.id,
            name=Name(c.name_en, c.name_ar),
            lifecycle=c.lifecycle,
            industry=c.industry,
            website=c.website,
            domain=c.domain,
            email=c.email,
            phone=c.phone,
            tax_id=c.tax_id,
            notes=c.notes,
            owner=people.get(c.owner_id),
            account_manager=people.get(c.account_manager_id) if c.account_manager_id else None,
            contacts_count=getattr(c, "contacts_count", 0),
            version=c.version,
            created_at=c.created_at,
            updated_at=c.updated_at,
            can_edit=bool(getattr(c, "can_edit", False)),
        )
        for c in companies
    ]


# queries ---------------------------------------------------------------------------------------------------------


def filtered(actor: Actor, *, q: str = "", lifecycle: str = "", owner_id: uuid.UUID | None = None) -> Any:
    queryset = _annotated(actor)
    if q.strip():
        queryset = queryset.filter(search_text__contains=search_key(q))
    if lifecycle:
        if lifecycle not in LIFECYCLES:
            raise invalid([FieldError("filter[lifecycle]", "invalid_choice")])
        queryset = queryset.filter(lifecycle=lifecycle)
    if owner_id is not None:
        queryset = queryset.filter(owner_id=owner_id)
    return queryset


def list_companies(
    actor: Actor,
    *,
    q: str = "",
    lifecycle: str = "",
    owner_id: uuid.UUID | None = None,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[CompanyView], str | None]:
    try:
        page = keyset_page(filtered(actor, q=q, lifecycle=lifecycle, owner_id=owner_id), cursor=cursor, limit=limit)
    except (InvalidCursor, ValueError) as exc:
        raise Problem("validation.invalid", str(exc)) from exc
    return _views(page.items), page.next_cursor


def get_company(actor: Actor, company_id: uuid.UUID) -> CompanyView:
    company = _annotated(actor).filter(id=company_id).first()
    if company is None:
        raise Problem("not_found")
    return _views([company])[0]


# commands --------------------------------------------------------------------------------------------------------


def _people_errors(owner_id: uuid.UUID, account_manager_id: uuid.UUID | None) -> list[FieldError]:
    wanted = {owner_id, *([account_manager_id] if account_manager_id else [])}
    staff = directory.active_staff(wanted)
    errors = []
    if owner_id not in staff:
        errors.append(FieldError("owner_id", "invalid_member"))
    if account_manager_id and account_manager_id not in staff:
        errors.append(FieldError("account_manager_id", "invalid_member"))
    return errors


def default_assignment(actor: Actor) -> tuple[uuid.UUID, uuid.UUID | None]:
    """A new record belongs to its creator. An account manager (scope C only) is also its account manager,
    so the record they create stays in their scope."""
    scopes = actor.scopes(MANAGE)
    manager = actor.membership_id if "C" in scopes and not scopes & {"A", "O", "T"} else None
    return actor.membership_id, manager


def _apply(company: Company, data: CompanyData) -> None:
    for name in (*COMPANY_FIELDS, "domain", "name_en_key", "name_ar_key", "search_text"):
        setattr(company, name, getattr(data, name))


def _in_scope_or_forbidden(actor: Actor, company: Company) -> None:
    # L-2: a record may only be created or reassigned within the caller's own scope.
    if not can(actor, MANAGE, company):
        raise Problem("policy.forbidden", "The owner or account manager is outside your scope.")


def create_company(
    actor: Actor,
    fields: Mapping[str, object],
    *,
    owner_id: uuid.UUID | None = None,
    account_manager_id: uuid.UUID | None = UNSET,
) -> CompanyView:
    data, errors = clean_company(fields)
    default_owner, default_manager = default_assignment(actor)
    owner_id = owner_id or default_owner
    manager_id = default_manager if account_manager_id is UNSET else account_manager_id
    errors += _people_errors(owner_id, manager_id)
    if errors or data is None:
        raise invalid(errors)
    if conflict := duplicates(actor, Company, data.duplicate_keys()):
        raise conflict
    now = clock.now()
    company = Company(
        owner_id=owner_id,
        account_manager_id=manager_id,
        created_by_id=actor.membership_id,
        created_at=now,
        updated_at=now,
    )
    _apply(company, data)
    save_unique(company, force_insert=True)
    _in_scope_or_forbidden(actor, company)
    audit.record(
        "crm.company.created",
        "company",
        company.id,
        plain({f: getattr(company, f) for f in (*COMPANY_FIELDS, "owner_id", "account_manager_id")}),
        actor_id=actor.identity_id,
    )
    outbox.emit("crm.company_created", {"company_id": str(company.id)})
    return get_company(actor, company.id)


def update_company(
    actor: Actor,
    company_id: uuid.UUID,
    changes: Mapping[str, object],
    *,
    expected_version: int | None,
    owner_id: uuid.UUID | None = UNSET,
    account_manager_id: uuid.UUID | None = UNSET,
) -> CompanyView:
    company = Company.objects.select_for_update().filter(scope_filter(actor, READ, Company), id=company_id).first()
    if company is None:
        raise Problem("not_found")
    if not can(actor, MANAGE, company):
        raise Problem("policy.forbidden")
    check_version(company.version, expected_version)
    before = {f: getattr(company, f) for f in (*COMPANY_FIELDS, "owner_id", "account_manager_id")}
    data, errors = clean_company({f: before[f] for f in COMPANY_FIELDS} | dict(changes))
    new_owner = company.owner_id if owner_id is UNSET or owner_id is None else owner_id
    new_manager = company.account_manager_id if account_manager_id is UNSET else account_manager_id
    errors += _people_errors(new_owner, new_manager)
    if errors or data is None:
        raise invalid(errors)
    if conflict := duplicates(actor, Company, data.duplicate_keys(), exclude=company.id):
        raise conflict
    _apply(company, data)
    company.owner_id, company.account_manager_id = new_owner, new_manager
    after = {f: getattr(company, f) for f in before}
    diff = {f: [before[f], after[f]] for f in before if before[f] != after[f]}
    if not diff:
        return get_company(actor, company.id)
    company.version += 1
    company.updated_at = clock.now()
    save_unique(company)
    _in_scope_or_forbidden(actor, company)
    audit.record("crm.company.updated", "company", company.id, plain(diff), actor_id=actor.identity_id)
    outbox.emit("crm.company_updated", {"company_id": str(company.id), "fields": sorted(diff)})
    return get_company(actor, company.id)
