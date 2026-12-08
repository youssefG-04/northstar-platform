"""Company use cases (FR-CRM-01, proof slice S0.8). Each command runs in the request's tenant transaction."""

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from django.db import models

from contexts.iam import directory
from contexts.iam.policy import Actor, can, can_annotation, scope_filter
from contexts.org.application import queries as org
from kernel import audit, clock, outbox
from kernel.pagination import InvalidCursor, keyset_page
from kernel.problems import Problem

from ..domain.normalize import search_key
from ..domain.records import COMPANY_FIELDS, LIFECYCLES, CompanyData, FieldError, clean_company
from ..infrastructure.models import Company
from ..policies import MANAGE, READ, REASSIGN, REPORTS
from . import settings
from .common import Member, check_version, duplicates, invalid, members, plain, save_unique

UNSET: Any = object()


@dataclass(frozen=True)
class Name:
    en: str
    ar: str


@dataclass(frozen=True)
class UnitView:
    id: uuid.UUID
    name: Name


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
    team: UnitView | None
    custom: dict[str, Any]
    archived: bool
    merged_into_id: uuid.UUID | None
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
    units = org.unit_refs(c.owning_unit_id for c in companies)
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
            team=(
                UnitView(c.owning_unit_id, Name(units[c.owning_unit_id].name_en, units[c.owning_unit_id].name_ar))
                if c.owning_unit_id in units
                else None
            ),
            custom=dict(c.custom),
            archived=c.archived_at is not None,
            merged_into_id=c.merged_into_id,
            contacts_count=getattr(c, "contacts_count", 0),
            version=c.version,
            created_at=c.created_at,
            updated_at=c.updated_at,
            can_edit=bool(getattr(c, "can_edit", False)),
        )
        for c in companies
    ]


# queries ---------------------------------------------------------------------------------------------------------


def filtered(
    actor: Actor,
    *,
    q: str = "",
    lifecycle: str = "",
    owner_id: uuid.UUID | None = None,
    unit_id: uuid.UUID | None = None,
    archived: bool = False,
) -> Any:
    queryset = _annotated(actor)
    queryset = queryset.filter(archived_at__isnull=not archived)
    if unit_id is not None:
        queryset = queryset.filter(owning_unit_id=unit_id)  # narrows the caller's scope; never widens it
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
    unit_id: uuid.UUID | None = None,
    archived: bool = False,
    cursor: str | None = None,
    limit: int = 50,
) -> tuple[list[CompanyView], str | None]:
    try:
        queryset = filtered(actor, q=q, lifecycle=lifecycle, owner_id=owner_id, unit_id=unit_id, archived=archived)
        page = keyset_page(queryset, cursor=cursor, limit=limit)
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


@dataclass(frozen=True)
class Assignable:
    everyone: bool
    ids: frozenset[uuid.UUID]

    def allows(self, membership_id: uuid.UUID) -> bool:
        return self.everyone or membership_id in self.ids


def assignable(actor: Actor) -> Assignable:
    """Whom the actor may make the owner of a record (ADR-0029): anyone (scope A); the people placed in the units
    their leadership covers (T, D); otherwise only themselves."""
    scopes = actor.scopes(REASSIGN)
    if "A" in scopes:
        return Assignable(True, frozenset())
    ids = {actor.membership_id}
    for scope in scopes & {"T", "D"}:
        ids |= org.members_of(org.coverage(actor, scope).unit_ids)
    return Assignable(False, frozenset(ids))


def check_assignment(actor: Actor, owner_changed: bool, owner_id: uuid.UUID, manager_changed: bool) -> None:
    """Changing who owns or manages a record is the separate `crm.reassign` permission (Salesforce's Transfer
    Record); the new owner must be someone the actor may assign to (L-2)."""
    if not (owner_changed or manager_changed):
        return
    if not actor.scopes(REASSIGN):
        raise Problem("policy.forbidden", "Reassigning records needs the reassign permission.")
    if owner_changed and not assignable(actor).allows(owner_id):
        raise Problem("policy.forbidden", "The new owner is outside your teams.")


def assignee_list(actor: Actor) -> list[Member]:
    reach = assignable(actor)
    ids = directory.all_active_staff() if reach.everyone else directory.active_staff(reach.ids)
    people = members(ids)
    return sorted(people.values(), key=lambda m: m.email)


def stamp(record: Any) -> None:
    """The owner's current home unit (ADR-0029): hierarchical scopes filter on it. Works for every sales record
    (companies, leads, opportunities, activities)."""
    record.owning_unit_id = org.home_units([record.owner_id]).get(record.owner_id)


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
    custom: Mapping[str, Any] | None = None,
) -> CompanyView:
    data, errors = clean_company(fields)
    default_owner, default_manager = default_assignment(actor)
    owner_id = owner_id or default_owner
    manager_id = default_manager if account_manager_id is UNSET else account_manager_id
    check_assignment(actor, owner_id != default_owner, owner_id, manager_id != default_manager)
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
    company.custom = settings.custom_values("companies", {}, custom)
    stamp(company)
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
    custom: Mapping[str, Any] | None = None,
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
    check_assignment(actor, new_owner != company.owner_id, new_owner, new_manager != company.account_manager_id)
    errors += _people_errors(new_owner, new_manager)
    if errors or data is None:
        raise invalid(errors)
    if conflict := duplicates(actor, Company, data.duplicate_keys(), exclude=company.id):
        raise conflict
    _apply(company, data)
    if new_owner != company.owner_id:
        company.owner_id = new_owner
        stamp(company)
    company.account_manager_id = new_manager
    if custom is not None:
        new_custom = settings.custom_values("companies", company.custom, custom)
        if new_custom != company.custom:
            before["custom"], company.custom = company.custom, new_custom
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


MAX_BULK = 500


def reassign_companies(actor: Actor, company_ids: list[uuid.UUID], owner_id: uuid.UUID) -> int:
    """Hand a set of records to one owner, all or nothing (vacancies, team changes)."""
    if not 1 <= len(set(company_ids)) <= MAX_BULK:
        raise invalid([FieldError("company_ids", "invalid")])
    wanted = set(company_ids)
    rows = list(Company.objects.select_for_update().filter(scope_filter(actor, REASSIGN, Company), id__in=wanted))
    if len(rows) != len(wanted):
        raise Problem("not_found")  # one or more records are outside the caller's reach: nothing changes
    check_assignment(actor, True, owner_id, False)
    if _people_errors(owner_id, None):
        raise invalid([FieldError("owner_id", "invalid_member")])
    unit = org.home_units([owner_id]).get(owner_id)
    now = clock.now()
    changed = [c for c in rows if c.owner_id != owner_id]
    for company in changed:
        audit.record(
            "crm.company.reassigned",
            "company",
            company.id,
            plain({"owner_id": [company.owner_id, owner_id], "owning_unit_id": [company.owning_unit_id, unit]}),
            actor_id=actor.identity_id,
        )
    Company.objects.filter(id__in=[c.id for c in changed]).update(
        owner_id=owner_id, owning_unit_id=unit, version=models.F("version") + 1, updated_at=now
    )
    # Positive filter only: an organization-wide scope is an empty Q(), and exclude(Q()) does not mean "nothing".
    kept = set(Company.objects.filter(scope_filter(actor, MANAGE, Company), id__in=wanted).values_list("id", flat=True))
    if kept != wanted:
        raise Problem("policy.forbidden", "The new owner is outside your teams.")
    if changed:
        outbox.emit("crm.companies_reassigned", {"count": len(changed), "owner_id": str(owner_id)})
    return len(changed)


def restamp_owner(membership_id: uuid.UUID, old_unit: uuid.UUID | None, new_unit: uuid.UUID | None) -> None:
    """Hook for org moves with "records follow": the owner's records move with them, in the same transaction."""
    Company.objects.filter(owner_id=membership_id, owning_unit_id=old_unit).update(owning_unit_id=new_unit)


@dataclass(frozen=True)
class UnitCounts:
    team: UnitView | None
    prospect: int
    client: int
    former: int
    total: int


def clients_by_unit(actor: Actor) -> list[UnitCounts]:
    """Sales report: clients by owning team and stage, over exactly the rows the reports scope allows."""
    rows = (
        Company.objects.filter(scope_filter(actor, REPORTS, Company))
        .values("owning_unit_id")
        .annotate(
            prospect=models.Count("id", filter=models.Q(lifecycle="prospect")),
            client=models.Count("id", filter=models.Q(lifecycle="client")),
            former=models.Count("id", filter=models.Q(lifecycle="former")),
            total=models.Count("id"),
        )
        .order_by("owning_unit_id")
    )
    units = org.unit_refs(r["owning_unit_id"] for r in rows)
    result = []
    for r in rows:
        ref = units.get(r["owning_unit_id"])
        team = UnitView(ref.id, Name(ref.name_en, ref.name_ar)) if ref else None
        result.append(UnitCounts(team, r["prospect"], r["client"], r["former"], r["total"]))
    return result


def set_archived(actor: Actor, company_id: uuid.UUID, archived: bool, *, expected_version: int | None) -> CompanyView:
    """Archive (or restore) a company. Business records are never deleted."""
    company = Company.objects.select_for_update().filter(scope_filter(actor, READ, Company), id=company_id).first()
    if company is None:
        raise Problem("not_found")
    if not can(actor, MANAGE, company):
        raise Problem("policy.forbidden")
    check_version(company.version, expected_version)
    if company.merged_into_id is not None:
        raise Problem("state.invalid_transition", "A merged company stays archived.")
    if archived == (company.archived_at is not None):
        return get_company(actor, company.id)
    company.archived_at = clock.now() if archived else None
    company.version += 1
    company.updated_at = clock.now()
    company.save(update_fields=["archived_at", "version", "updated_at"])
    audit.record("crm.company.archived" if archived else "crm.company.restored", "company", company.id, {},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_company(actor, company.id)


def merge_companies(actor: Actor, duplicate_id: uuid.UUID, survivor_id: uuid.UUID) -> CompanyView:
    """FR-CRM-01: merge a duplicate into the surviving company. Contacts, opportunities and activities move to the
    survivor; the duplicate is archived, points at the survivor and gives up its duplicate keys. Both companies must
    be the actor's to manage. Owners of moved records do not change."""
    from ..infrastructure.models import Activity, Contact, Opportunity

    rows = {
        c.id: c
        for c in Company.objects.select_for_update().filter(
            scope_filter(actor, READ, Company), id__in=[duplicate_id, survivor_id], archived_at__isnull=True
        )
    }
    if duplicate_id not in rows or survivor_id not in rows:
        raise Problem("not_found")  # checked first: the answer never depends on ids the actor cannot see
    if duplicate_id == survivor_id:
        raise invalid([FieldError("survivor_id", "self")])
    duplicate, survivor = rows[duplicate_id], rows[survivor_id]
    if not (can(actor, MANAGE, duplicate) and can(actor, MANAGE, survivor)):
        raise Problem("policy.forbidden")
    moved = {
        "contacts": Contact.objects.filter(company=duplicate).update(company=survivor),
        "opportunities": Opportunity.objects.filter(company=duplicate).update(company=survivor),
        "activities": Activity.objects.filter(company=duplicate).update(company=survivor),
    }
    now = clock.now()
    duplicate.archived_at, duplicate.merged_into = now, survivor
    duplicate.name_en_key = duplicate.name_ar_key = duplicate.domain = duplicate.tax_id = ""
    duplicate.version += 1
    duplicate.updated_at = now
    duplicate.save()
    survivor.version += 1
    survivor.updated_at = now
    survivor.save(update_fields=["version", "updated_at"])
    audit.record(
        "crm.company.merged",
        "company",
        survivor.id,
        plain({"merged": duplicate.id, **moved}),
        actor_id=actor.identity_id,
    )
    outbox.emit("crm.companies_merged", {"survivor_id": str(survivor.id), "merged_id": str(duplicate.id)})
    return get_company(actor, survivor.id)


def mark_client(actor: Actor, company_id: uuid.UUID) -> None:
    """Called by the commercial module when an agreement is created (L-9: the company becomes a client)."""
    company = Company.objects.select_for_update().filter(scope_filter(actor, READ, Company), id=company_id).first()
    if company is None or company.lifecycle == "client":
        return
    before = company.lifecycle
    company.lifecycle = "client"
    company.version += 1
    company.updated_at = clock.now()
    company.save(update_fields=["lifecycle", "version", "updated_at"])
    audit.record("crm.company.updated", "company", company.id, {"lifecycle": [before, "client"]},
                 actor_id=actor.identity_id)  # fmt: skip


def company_names(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """Names for contexts that show a company beside their own records."""
    rows = Company.objects.filter(id__in=set(ids)).values_list("id", "name_en", "name_ar")
    return {key: (en, ar) for key, en, ar in rows}


def in_scope(actor: Actor, permission: str, company_id: uuid.UUID) -> bool:
    """Whether another context's permission (the client portal's) reaches this company."""
    return Company.objects.filter(scope_filter(actor, permission, Company), id=company_id).exists()


def managed_companies(membership_id: uuid.UUID) -> "models.QuerySet[Company, uuid.UUID]":
    """The ids of the client accounts a person manages (a subquery), for the C scope of analytics."""
    return Company.objects.filter(account_manager_id=membership_id).values_list("id", flat=True)


def account_managers(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    """The account manager of each company that has one, for the people analytics alerts."""
    rows = Company.objects.filter(id__in=set(ids), account_manager_id__isnull=False)
    return dict(rows.values_list("id", "account_manager_id"))
