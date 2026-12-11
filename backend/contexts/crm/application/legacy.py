"""CRM records from the legacy platform (FR-MIG-01; ADR-0051), loaded as they were into a new organization: lead
sources, the pipeline and its stages, companies, contacts, leads, opportunities, activities and sales targets.

Every record passes the same field rules as one typed in (domain/records.py, pipeline.py, activities.py). A value
those rules refuse in an optional field (an e-mail, a phone, a website), or one another record already holds where
Northstar keeps it unique, is cleared and reported. A record that cannot exist without what was refused (no name, no
company) is kept aside and reported, with the records that depend on it. Owners keep their records; each record is
credited to its owner's home unit (ADR-0029). The importer (contexts.migration) calls it inside the organization's
tenant context and audits the import.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from contexts.org.application import queries as org
from kernel import clock
from kernel.ids import uuid7

from ..domain.activities import STATUSES as ACTIVITY_STATUSES
from ..domain.activities import check_links, clean_activity
from ..domain.pipeline import LEAD_STATUSES, StageSpec, check_stages, clean_lead, clean_opportunity
from ..domain.records import FieldError, clean_company, clean_contact
from ..infrastructure.models import (
    Activity,
    Company,
    Contact,
    Lead,
    LeadSource,
    Opportunity,
    Pipeline,
    SalesTarget,
    Stage,
)

COMPANIES, CONTACTS, LEADS = "crm.companies", "crm.contacts", "crm.leads"
OPPORTUNITIES, ACTIVITIES, TARGETS = "crm.opportunities", "crm.activities", "crm.sales_targets"
# Fields a record can lose and still be what it was; anything else refused keeps the record aside.
OPTIONAL = {
    COMPANIES: ("industry", "website", "email", "phone", "tax_id"),
    CONTACTS: ("job_title", "email", "phone", "preferred_channel"),
    LEADS: ("company_name", "contact_name", "email", "phone", "industry", "priority", "value_minor",
            "interested_services", "next_followup"),
    OPPORTUNITIES: ("value_minor", "expected_close", "services", "competitors"),
    ACTIVITIES: ("due_at",),
}  # fmt: skip
EMPTY: dict[str, Any] = {
    "value_minor": 0, "interested_services": [], "services": [], "next_followup": None, "expected_close": None,
    "due_at": None,
}  # fmt: skip
LIMITS = {"name": 200, "name_en": 200, "name_ar": 200, "subject": 200, "company_name": 200, "contact_name": 200,
          "industry": 100, "job_title": 120, "competitors": 500, "notes": 5000}  # fmt: skip


@dataclass(frozen=True)
class StageIn:
    id: uuid.UUID
    name_en: str
    probability: int
    outcome: str  # open | won | lost


@dataclass(frozen=True)
class CompanyIn:
    id: uuid.UUID
    fields: Mapping[str, Any]  # the company fields of domain/records.py
    owner_id: uuid.UUID
    created_at: datetime | None = None


@dataclass(frozen=True)
class ContactIn:
    id: uuid.UUID
    company_id: uuid.UUID
    fields: Mapping[str, Any]
    created_at: datetime | None = None


@dataclass(frozen=True)
class LeadIn:
    id: uuid.UUID
    fields: Mapping[str, Any]  # the lead fields of domain/pipeline.py
    status: str  # one of LEAD_STATUSES; "converted" only with a converted opportunity
    source_id: uuid.UUID | None
    owner_id: uuid.UUID
    converted_opportunity_id: uuid.UUID | None = None
    created_at: datetime | None = None


@dataclass(frozen=True)
class OpportunityIn:
    id: uuid.UUID
    fields: Mapping[str, Any]
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    stage_id: uuid.UUID
    probability: int
    actual_close: date | None
    lost_reason: str
    owner_id: uuid.UUID
    created_at: datetime | None = None


@dataclass(frozen=True)
class ActivityIn:
    id: uuid.UUID
    fields: Mapping[str, Any]  # kind, subject, due_at (aware), notes
    status: str
    outcome: str
    links: Mapping[str, uuid.UUID | None]  # company_id, contact_id, lead_id, opportunity_id
    owner_id: uuid.UUID
    created_at: datetime | None = None


@dataclass(frozen=True)
class TargetIn:
    id: uuid.UUID
    month: date
    unit_id: uuid.UUID | None
    member_id: uuid.UUID | None
    amount_minor: int
    currency: str


@dataclass(frozen=True)
class Records:
    pipeline_name: str = "Sales pipeline"
    sources: tuple[tuple[uuid.UUID, str], ...] = ()
    stages: tuple[StageIn, ...] = ()
    companies: tuple[CompanyIn, ...] = ()
    contacts: tuple[ContactIn, ...] = ()
    leads: tuple[LeadIn, ...] = ()
    opportunities: tuple[OpportunityIn, ...] = ()
    activities: tuple[ActivityIn, ...] = ()
    targets: tuple[TargetIn, ...] = ()


@dataclass(frozen=True)
class Aside:
    entity: str
    id: uuid.UUID
    reason: str


@dataclass(frozen=True)
class Cleared:
    entity: str
    id: uuid.UUID
    field: str
    value: str
    reason: str  # "invalid" or "duplicate"


@dataclass
class Loaded:
    counts: dict[str, int] = field(default_factory=dict)
    aside: list[Aside] = field(default_factory=list)
    cleared: list[Cleared] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def kept_aside(self, entity: str) -> set[uuid.UUID]:
        return {a.id for a in self.aside if a.entity == entity}


Cleaner = Callable[[Mapping[str, object]], tuple[Any, list[FieldError]]]


def _clean(entity: str, record_id: uuid.UUID, raw: Mapping[str, Any], cleaner: Cleaner, out: Loaded) -> Any:
    """The cleaned record, after clearing refused optional fields; None (and kept aside) when that is not enough."""
    fields = {k: (v[: LIMITS[k]] if isinstance(v, str) and k in LIMITS else v) for k, v in raw.items()}
    for _ in range(3):
        data, errors = cleaner(fields)
        if not errors:
            return data
        refused = {"preferred_channel" if e.code == "channel_missing" else e.field for e in errors}
        if not refused <= set(OPTIONAL.get(entity, ())):
            out.aside.append(Aside(entity, record_id, ", ".join(f"{e.field}: {e.code}" for e in errors)))
            return None
        for name in sorted(refused):
            out.cleared.append(Cleared(entity, record_id, name, str(fields.get(name)), "invalid"))
            fields[name] = EMPTY.get(name, "")
    out.aside.append(Aside(entity, record_id, "its fields could not be made valid"))
    return None


def _unique(
    entity: str, record_id: uuid.UUID, values: dict[str, str], seen: dict[str, set[str]], out: Loaded
) -> dict[str, str]:
    """Northstar keeps these values unique: a value another record already holds is cleared on this one."""
    kept = {}
    for name, value in values.items():
        taken = seen.setdefault(name, set())
        if value and value in taken:
            out.cleared.append(Cleared(entity, record_id, name, value, "duplicate"))
            value = ""
        taken.add(value)
        kept[name] = value
    return kept


def _pipeline(records: Records, out: Loaded) -> dict[uuid.UUID, Stage]:
    pipeline = Pipeline(name_en=records.pipeline_name, is_default=True)
    pipeline.save(force_insert=True)
    specs = []
    for s in records.stages:
        probability = {"won": 100, "lost": 0}.get(s.outcome, max(0, min(100, s.probability)))
        specs.append((s.id, StageSpec(s.name_en.strip()[:120], "", probability, s.outcome)))
    for outcome, name in (("won", "Won"), ("lost", "Lost")):
        if outcome not in {spec.outcome for _, spec in specs}:
            specs.append((uuid7(), StageSpec(name, "", 100 if outcome == "won" else 0, outcome)))
            out.notes.append(f"the legacy pipeline had no {outcome} stage: a {name!r} stage was added")
    if not any(spec.outcome == "open" for _, spec in specs):
        specs.insert(0, (uuid7(), StageSpec("Open", "", 10, "open")))
        out.notes.append("the legacy pipeline had no open stage: an 'Open' stage was added")
    if errors := check_stages([spec for _, spec in specs]):
        raise ValueError(f"the legacy pipeline cannot be used: {errors}")
    stages = {}
    for position, (stage_id, spec) in enumerate(specs):
        stage = Stage(id=stage_id, pipeline=pipeline, name_en=spec.name_en, position=position,
                      probability=spec.probability, outcome=spec.outcome)  # fmt: skip
        stage.save(force_insert=True)
        stages[stage_id] = stage
    return stages


def load(records: Records, *, by: uuid.UUID) -> Loaded:
    """`by` is the membership the records name as their author (who created them, who set a target)."""
    out = Loaded()
    now = clock.now()
    LeadSource.objects.bulk_create([LeadSource(id=i, name_en=n.strip()[:120]) for i, n in records.sources])
    stages = _pipeline(records, out)
    owners = {
        *(r.owner_id for r in records.companies),
        *(r.owner_id for r in records.leads),
        *(r.owner_id for r in records.opportunities),
        *(r.owner_id for r in records.activities),
    }
    homes = org.home_units(list(owners))

    seen: dict[str, set[str]] = {}
    companies: list[Company] = []
    for c in records.companies:
        data = _clean(COMPANIES, c.id, c.fields, clean_company, out)
        if data is None:
            continue
        name_en, key = data.name_en, data.name_en_key
        n = 2
        while key and key in seen.setdefault("name_en_key", set()):
            name_en, key = f"{data.name_en} ({n})", f"{data.name_en_key} ({n})"
            n += 1
        if name_en != data.name_en:
            out.notes.append(f"company {data.name_en!r} appears more than once: imported as {name_en!r}; merge them "
                             "in Northstar if they are the same")  # fmt: skip
        seen["name_en_key"].add(key)
        unique = _unique(COMPANIES, c.id, {"domain": data.domain, "tax_id": data.tax_id}, seen, out)
        name_ar_key = data.name_ar_key if data.name_ar_key not in seen.setdefault("name_ar_key", set()) else ""
        seen["name_ar_key"].add(name_ar_key)
        companies.append(Company(
            id=c.id, name_en=name_en, name_ar=data.name_ar, lifecycle=data.lifecycle, industry=data.industry,
            website=data.website, email=data.email, phone=data.phone, tax_id=unique["tax_id"], notes=data.notes,
            domain=unique["domain"], name_en_key=key, name_ar_key=name_ar_key, search_text=data.search_text,
            owner_id=c.owner_id, owning_unit_id=homes.get(c.owner_id), created_by_id=by,
            created_at=c.created_at or now, updated_at=c.created_at or now,
        ))  # fmt: skip
    Company.objects.bulk_create(companies)
    loaded_companies = {c.id for c in companies}

    contacts: list[Contact] = []
    contact_seen: dict[str, set[str]] = {}
    for k in records.contacts:
        if k.company_id not in loaded_companies:
            out.aside.append(Aside(CONTACTS, k.id, "its company was kept aside"))
            continue
        data = _clean(CONTACTS, k.id, k.fields, clean_contact, out)
        if data is None:
            continue
        unique = _unique(CONTACTS, k.id, {"email": data.email, "phone_key": data.phone_key}, contact_seen, out)
        contacts.append(Contact(
            id=k.id, company_id=k.company_id, name=data.name, job_title=data.job_title, email=unique["email"],
            phone=data.phone if unique["phone_key"] or not data.phone_key else "", phone_key=unique["phone_key"],
            preferred_channel=data.preferred_channel if unique["email"] or data.preferred_channel != "email" else "",
            notes=data.notes, search_text=data.search_text, created_by_id=by, created_at=k.created_at or now,
            updated_at=k.created_at or now,
        ))  # fmt: skip
    Contact.objects.bulk_create(contacts)
    loaded_contacts = {k.id for k in contacts}

    leads: dict[uuid.UUID, Lead] = {}
    lead_seen: dict[str, set[str]] = {}
    for le in records.leads:
        data = _clean(LEADS, le.id, le.fields, clean_lead, out)
        if data is None:
            continue
        unique = _unique(LEADS, le.id, {"email": data.email, "phone_key": data.phone_key}, lead_seen, out)
        status = le.status if le.status in LEAD_STATUSES and le.status != "converted" else "qualified"
        leads[le.id] = Lead(
            id=le.id, name=data.name, company_name=data.company_name, contact_name=data.contact_name,
            email=unique["email"], phone=data.phone if unique["phone_key"] or not data.phone_key else "",
            phone_key=unique["phone_key"], industry=data.industry, source_id=le.source_id, status=status,
            priority=data.priority, value_minor=data.value_minor, currency=data.currency,
            interested_services=data.interested_services, next_followup=data.next_followup, notes=data.notes,
            owner_id=le.owner_id, owning_unit_id=homes.get(le.owner_id), search_text=data.search_text,
            created_by_id=by, created_at=le.created_at or now, updated_at=le.created_at or now,
        )  # fmt: skip
    Lead.objects.bulk_create(list(leads.values()))
    lead_of = {le.converted_opportunity_id: le.id for le in records.leads
               if le.converted_opportunity_id and le.id in leads}  # fmt: skip

    opportunities: list[Opportunity] = []
    for o in records.opportunities:
        if o.company_id not in loaded_companies:
            out.aside.append(Aside(OPPORTUNITIES, o.id, "its company was kept aside"))
            continue
        data = _clean(OPPORTUNITIES, o.id, o.fields, clean_opportunity, out)
        if data is None:
            continue
        stage = stages[o.stage_id]
        unit = homes.get(o.owner_id)
        closed = stage.outcome != "open"
        opportunities.append(Opportunity(
            id=o.id, name=data.name, company_id=o.company_id,
            contact_id=o.contact_id if o.contact_id in loaded_contacts else None, pipeline_id=stage.pipeline_id,
            stage=stage, probability={"won": 100, "lost": 0}.get(stage.outcome, max(0, min(100, o.probability))),
            value_minor=data.value_minor, currency=data.currency, expected_close=data.expected_close,
            actual_close=o.actual_close if closed else None, lost_reason=o.lost_reason if stage.outcome == "lost"
            else "", services=data.services, competitors=data.competitors, notes=data.notes, owner_id=o.owner_id,
            owning_unit_id=unit, closed_unit_id=unit if closed else None, closed_owner_id=o.owner_id if closed
            else None, lead_id=lead_of.get(o.id), search_text=data.search_text, created_by_id=by,
            created_at=o.created_at or now, updated_at=o.created_at or now,
        ))  # fmt: skip
    Opportunity.objects.bulk_create(opportunities)
    loaded_opportunities = {o.id for o in opportunities}
    opened = {o.id: o.created_at for o in opportunities}
    for opportunity_id, lead_id in lead_of.items():
        if opportunity_id in opened:  # converted means a linked opportunity (L-3)
            Lead.objects.filter(id=lead_id).update(
                status="converted", converted_opportunity_id=opportunity_id, converted_at=opened[opportunity_id]
            )

    loaded = {"company_id": loaded_companies, "contact_id": loaded_contacts, "lead_id": set(leads),
              "opportunity_id": loaded_opportunities}  # fmt: skip
    activities: list[Activity] = []
    for a in records.activities:
        links = {k: v for k, v in a.links.items() if v is not None and v in loaded.get(k, set())}
        if check_links(links):
            out.aside.append(Aside(ACTIVITIES, a.id, "none of its records was imported"))
            continue
        data = _clean(ACTIVITIES, a.id, a.fields, clean_activity, out)
        if data is None:
            continue
        status = a.status if a.status in ACTIVITY_STATUSES else "open"
        activities.append(Activity(
            id=a.id, kind=data.kind, subject=data.subject, due_at=data.due_at, status=status,
            done_at=(data.due_at or a.created_at or now) if status == "done" else None, outcome=a.outcome,
            notes=data.notes, owner_id=a.owner_id, owning_unit_id=homes.get(a.owner_id), created_by_id=by,
            created_at=a.created_at or now, updated_at=a.created_at or now, **links,
        ))  # fmt: skip
    Activity.objects.bulk_create(activities)

    targets: list[SalesTarget] = []
    subjects: set[tuple[date, uuid.UUID | None, uuid.UUID | None, str]] = set()
    for t in records.targets:
        subject = (t.month, t.unit_id, None) if t.unit_id else (t.month, None, t.member_id)
        if (t.unit_id is None) == (t.member_id is None) or (*subject, t.currency) in subjects or t.amount_minor < 0:
            out.aside.append(Aside(TARGETS, t.id, "a target is for one team or one person, once a month"))
            continue
        subjects.add((*subject, t.currency))
        targets.append(SalesTarget(id=t.id, month=t.month.replace(day=1), unit_id=t.unit_id, member_id=t.member_id,
                                   amount_minor=t.amount_minor, currency=t.currency, set_by_id=by))  # fmt: skip
    SalesTarget.objects.bulk_create(targets)

    out.counts = {
        "lead_sources": len(records.sources), "pipeline_stages": len(stages), "companies": len(companies),
        "contacts": len(contacts), "leads": len(leads), "opportunities": len(opportunities),
        "activities": len(activities), "sales_targets": len(targets),
    }  # fmt: skip
    return out


def converted(pairs: Mapping[uuid.UUID, tuple[uuid.UUID, datetime]]) -> int:
    """Opportunities that became agreements (L-5): {opportunity: (agreement, when)}. They keep their company, stage
    and value from now on."""
    for opportunity_id, (agreement_id, when) in pairs.items():
        Opportunity.objects.filter(id=opportunity_id).update(agreement_ref=agreement_id, converted_at=when)
    return len(pairs)


def totals() -> dict[str, int]:
    """For the post-load reconciliation: records by interchange entity."""
    return {
        COMPANIES: Company.objects.count(), CONTACTS: Contact.objects.count(), LEADS: Lead.objects.count(),
        OPPORTUNITIES: Opportunity.objects.count(), ACTIVITIES: Activity.objects.count(),
        TARGETS: SalesTarget.objects.count(), "crm.lead_sources": LeadSource.objects.count(),
    }  # fmt: skip
