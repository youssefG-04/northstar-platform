"""Part 5b of the import (FR-MIG-01; ADR-0051): what the interchange's CRM and commercial records become, before
anything is written. The CRM and commercial contexts' legacy loaders load them; a record they cannot load is kept
aside with the importer's other held records.

What the legacy kept and Northstar has no field for (a lead's qualification and score, a contact's role) is added to
the record's notes, so nobody loses it.
"""

import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from contexts.commercial.application import legacy as commercial_legacy
from contexts.crm.application import legacy as crm_legacy

from ..domain import interchange as ic
from .reading import Interchange
from .reading import date_or_none as _date
from .reading import note as _note
from .reading import uuid_or_none as _uuid

Row = dict[str, Any]
FROM_LEGACY = "From the legacy platform:"


@dataclass
class SalesPlan:
    crm: crm_legacy.Records
    services: tuple[commercial_legacy.ServiceIn, ...]
    proposals: list[commercial_legacy.ProposalIn]
    agreements: list[commercial_legacy.AgreementIn]
    rows: dict[tuple[str, uuid.UUID], Row] = field(default_factory=dict)  # to keep aside what does not load
    lines_of: dict[uuid.UUID, list[Row]] = field(default_factory=dict)  # proposal -> its line rows
    legacy_totals: dict[uuid.UUID, int] = field(default_factory=dict)  # proposal -> the legacy total
    agreement_values: dict[uuid.UUID, tuple[str, int]] = field(default_factory=dict)  # agreement -> currency, value


def _with_legacy(notes: Any, *extras: str) -> str:
    kept = "; ".join(e for e in extras if e)
    text = str(notes or "").strip()
    return f"{text}\n\n{FROM_LEGACY} {kept}".strip() if kept else text


def _when(value: Any) -> datetime | None:
    if not value:
        return None
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return moment if moment.tzinfo else None


def _due(value: Any, zone: ZoneInfo) -> datetime | None:
    """Legacy due times were the agency's local time."""
    if not value:
        return None
    moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return moment if moment.tzinfo else moment.replace(tzinfo=zone)


def plan_sales(
    src: Interchange, *, by: uuid.UUID, member_of_profile: dict[str, uuid.UUID], unit_ids: set[uuid.UUID],
    timezone: str, migration_date: date, legal_entity_id: uuid.UUID, review: list[dict[str, Any]],
) -> SalesPlan:  # fmt: skip
    try:
        zone = ZoneInfo(timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        raise ic.InterchangeError(f"unknown time zone {timezone!r}") from None
    rows: dict[tuple[str, uuid.UUID], Row] = {}

    def keep(entity: str, row: Row) -> uuid.UUID:
        record_id = uuid.UUID(str(row["id"]))
        rows[(entity, record_id)] = row
        return record_id

    def owner(row: Row) -> uuid.UUID:
        return _uuid(row.get("owner_membership_id")) or by

    mapped: Counter[str] = Counter()
    sources = tuple((keep("crm.lead_sources", r), str(r.get("name_en") or "Source")) for r in
                    src.entity("crm.lead_sources"))  # fmt: skip
    stages = tuple(
        crm_legacy.StageIn(uuid.UUID(str(s["id"])), str(s.get("name_en") or "Stage"),
                           round(float(s.get("probability") or 0)), str(s.get("outcome") or "open").lower())
        for s in sorted(src.entity("crm.stages"), key=lambda s: (s.get("position") or 0, str(s["id"])))
    )  # fmt: skip
    if any(s.outcome not in ("open", "won", "lost") for s in stages):
        raise ic.InterchangeError("a legacy pipeline stage has an unknown outcome")

    companies = []
    for r in src.entity("crm.companies"):
        lifecycle = ic.LIFECYCLES.get(str(r.get("lifecycle") or "").lower())
        if lifecycle is None:
            mapped[f"company lifecycle {r.get('lifecycle')!r} imported as prospect"] += 1
        companies.append(crm_legacy.CompanyIn(keep("crm.companies", r), {
            "name_en": r.get("name_en") or "", "name_ar": r.get("name_ar") or "", "lifecycle": lifecycle or "prospect",
            "industry": r.get("industry") or "", "website": r.get("website") or "", "email": r.get("email") or "",
            "phone": r.get("phone") or "", "tax_id": r.get("tax_id") or "", "notes": r.get("notes") or "",
        }, owner(r), _when(r.get("created_at"))))  # fmt: skip
    contacts = []
    for r in src.entity("crm.contacts"):
        company = _uuid(r.get("company_id"))
        record_id = keep("crm.contacts", r)
        if company is None:
            contacts.append(crm_legacy.ContactIn(record_id, uuid.UUID(int=0), {}, None))  # kept aside: no company
            continue
        channel = str(r.get("preferred_channel") or "").lower()
        contacts.append(crm_legacy.ContactIn(record_id, company, {
            "name": r.get("name") or "", "job_title": r.get("job_title") or "", "email": r.get("email") or "",
            "phone": r.get("phone") or "", "preferred_channel": channel if channel in ("email", "phone", "whatsapp")
            else "", "notes": _with_legacy(r.get("notes"), f"role {r['role']}" if r.get("role") else ""),
        }, _when(r.get("created_at"))))  # fmt: skip

    status_names = {str(s["id"]): str(s.get("name_en") or "") for s in src.entity("crm.lead_statuses")}
    leads = []
    for r in src.entity("crm.leads"):
        name = status_names.get(str(r.get("status_id") or ""), "")
        status = ic.LEAD_STATUSES.get(name.strip().lower())
        if r.get("converted_opportunity_id"):
            status = "converted"
        elif status is None:
            mapped[f"lead status {name!r} imported as new"] += 1
        elif status != name.strip().lower():
            mapped[f"lead status {name!r} imported as {status}"] += 1
        priority = ic.PRIORITIES.get(str(r.get("priority") or "").lower(), "")
        extras = (f"status {name}" if name and status not in ("converted", name.strip().lower()) else "",
                  f"qualification {r['qualification']}" if r.get("qualification") else "",
                  f"score {r['score']:g}" if isinstance(r.get("score"), int | float) else "")  # fmt: skip
        leads.append(crm_legacy.LeadIn(keep("crm.leads", r), {
            "name": r.get("name") or "", "company_name": r.get("company_name") or "",
            "contact_name": r.get("contact_name") or "", "email": r.get("email") or "", "phone": r.get("phone") or "",
            "industry": r.get("industry") or "", "priority": priority,
            "value_minor": int(r.get("expected_value_minor") or 0), "currency": str(r.get("currency") or ""),
            "interested_services": [str(s) for s in r.get("interested_services") or []],
            "next_followup": str(r["next_followup"])[:10] if r.get("next_followup") else None,
            "notes": _with_legacy(r.get("notes"), *extras),
        }, status or "new", _uuid(r.get("source_id")), owner(r), _uuid(r.get("converted_opportunity_id")),
            _when(r.get("created_at"))))  # fmt: skip

    stage_ids = {s.id for s in stages}
    opportunities = []
    for r in src.entity("crm.opportunities"):
        stage = _uuid(r.get("stage_id"))
        if stage not in stage_ids:
            raise ic.InterchangeError(f"opportunity {r['id']}: its stage is not in the pipeline")
        opportunities.append(crm_legacy.OpportunityIn(
            keep("crm.opportunities", r), {
                "name": r.get("name") or "", "value_minor": int(r.get("value_minor") or 0),
                "currency": str(r.get("currency") or ""), "expected_close": r.get("expected_close"),
                "services": [str(s) for s in r.get("services") or []], "competitors": r.get("competitors") or "",
                "notes": r.get("notes") or "",
            },
            _uuid(r.get("company_id")) or uuid.UUID(int=0), _uuid(r.get("contact_id")), stage,
            round(float(r.get("probability") or 0)), _date(r.get("actual_close")), str(r.get("lost_reason") or ""),
            owner(r), _when(r.get("created_at")),
        ))  # fmt: skip

    activities = []
    for r in src.entity("crm.activities"):
        kind = ic.ACTIVITY_KINDS.get(str(r.get("kind") or "").lower())
        if kind is None:
            mapped[f"activity kind {r.get('kind')!r} imported as a task"] += 1
        status = ic.ACTIVITY_STATUSES.get(str(r.get("status") or "").lower())
        if status is None:
            mapped[f"activity status {r.get('status')!r} imported as open"] += 1
        activities.append(crm_legacy.ActivityIn(
            keep("crm.activities", r),
            {"kind": kind or "task", "subject": r.get("title") or "", "due_at": _due(r.get("due"), zone),
             "notes": r.get("notes") or ""},
            status or "open", str(r.get("outcome") or ""),
            {k: _uuid(r.get(k)) for k in ("company_id", "contact_id", "lead_id", "opportunity_id")}, owner(r),
            _when(r.get("created_at")),
        ))  # fmt: skip

    targets = []
    for r in src.entity("crm.sales_targets"):
        unit = _uuid(r.get("team_id"))
        member = member_of_profile.get(str(r.get("employee_profile_id") or ""))
        month = date.fromisoformat(f"{str(r['month'])[:7]}-01")
        targets.append(crm_legacy.TargetIn(keep("crm.sales_targets", r), month, unit if unit in unit_ids else None,
                                           None if unit in unit_ids else member, int(r.get("target_minor") or 0),
                                           str(r.get("currency") or "")))  # fmt: skip

    # commercial -------------------------------------------------------------------------------------------------
    services, unitless = [], 0
    for r in src.entity("commercial.services"):
        measure = str(r.get("unit") or "")
        unitless += not measure
        services.append(commercial_legacy.ServiceIn(keep("commercial.services", r), str(r.get("name_en") or ""),
                                                    str(r.get("description_en") or ""), measure or "item",
                                                    bool(r.get("active", True))))  # fmt: skip
    if unitless:
        detail = f"{unitless} services had no unit: imported as 'item'; set each service's unit in the catalogue"
        _note(review, "commercial.services", "configure", detail)
    deals = {str(o["id"]): o for o in src.entity("crm.opportunities")}
    lines_of: dict[uuid.UUID, list[Row]] = defaultdict(list)
    for li in src.entity("commercial.proposal_lines"):
        proposal = _uuid(li.get("proposal_id"))
        if proposal is not None:
            lines_of[proposal].append(li)
    proposals, legacy_totals = [], {}
    for r in src.entity("commercial.proposals"):
        record_id = keep("commercial.proposals", r)
        deal = deals.get(str(r.get("opportunity_id") or ""), {})
        status = ic.CLIENT_DECISIONS.get(str(r.get("client_status") or "").lower()) or ic.PROPOSAL_STATUSES.get(
            str(r.get("status") or "").lower(), "draft")  # fmt: skip
        created = _when(r.get("created_at"))
        issued = created.astimezone(zone).date() if created else _date(r.get("valid_until")) or migration_date
        proposals.append(commercial_legacy.ProposalIn(
            record_id, int(r.get("version") or 1), _uuid(r.get("parent_id")),
            _uuid(r.get("opportunity_id")) or uuid.UUID(int=0), _uuid(deal.get("company_id")) or uuid.UUID(int=0),
            _uuid(deal.get("contact_id")), legal_entity_id,
            str(r.get("currency") or ""), str(r.get("title") or "Proposal"), status, issued,
            _date(r.get("valid_until")) or issued, str(r.get("notes") or ""), int(r.get("discount_bp") or 0), owner(r),
            tuple(commercial_legacy.LineIn(uuid.UUID(str(li["id"])), _uuid(li.get("service_id")),
                                           str(li.get("description_en") or ""), Decimal(str(li.get("quantity") or 0)),
                                           int(li.get("unit_price_minor") or 0)) for li in lines_of[record_id]),
            created,
        ))  # fmt: skip
        legacy_totals[record_id] = int(r.get("legacy_total_minor") or 0)
    if any(li.get("tax_code") for rows_ in lines_of.values() for li in rows_):
        detail = "legacy proposal lines carry no tax code: imported without tax; finance confirms the tax treatment"
        _note(review, "commercial.proposals", "confirm", detail)

    agreements, values = [], {}
    for r in src.entity("commercial.agreements"):
        record_id = keep("commercial.agreements", r)
        start = _date(r.get("start_date")) or migration_date
        end, renewal = _date(r.get("end_date")), _date(r.get("renewal_date"))
        notice = (end - renewal).days if end and renewal and 0 <= (end - renewal).days <= 365 else 30
        terms = "\n\n".join(str(t) for t in (r.get("payment_terms_text"), r.get("notes")) if t)
        agreements.append(commercial_legacy.AgreementIn(
            record_id, str(r.get("name") or "Agreement"), _uuid(r.get("company_id")) or uuid.UUID(int=0),
            legal_entity_id, _uuid(r.get("opportunity_id")),
            _uuid(r.get("proposal_id")), str(r.get("type") or ""), str(r.get("currency") or ""),
            str(r.get("status") or ""), start, end, notice, terms, int(r.get("value_minor") or 0), owner(r),
            _when(r.get("created_at")),
        ))  # fmt: skip
        values[record_id] = (str(r.get("currency") or ""), int(r.get("value_minor") or 0))
    if retainers := sum(a.kind == "retainer" for a in agreements):
        detail = f"{retainers} retainer agreements were imported without a monthly fee: set it before billing"
        _note(review, "commercial.agreements", "configure", detail)
    if schedule := len(src.entity("commercial.billing_schedule_items")):
        _note(review, "commercial.billing_schedule_items", "confirm",
              f"{schedule} billing schedule items are kept aside: what was already billed is settled with the "
              "invoices (part 5c)")  # fmt: skip
    for detail, n in sorted(mapped.items()):
        _note(review, "crm", "confirm", f"{detail} ({n} records)")

    crm = crm_legacy.Records(
        sources=sources, stages=stages, companies=tuple(companies), contacts=tuple(contacts), leads=tuple(leads),
        opportunities=tuple(opportunities), activities=tuple(activities), targets=tuple(targets),
    )  # fmt: skip
    return SalesPlan(crm, tuple(services), proposals, agreements, rows, dict(lines_of), legacy_totals, values)


def commercial_records(
    sp: SalesPlan, crm: crm_legacy.Loaded
) -> tuple[commercial_legacy.Records, list[commercial_legacy.Aside]]:
    """The commercial records whose company and opportunity were loaded; the others are kept aside."""
    companies_out = crm.kept_aside(crm_legacy.COMPANIES)
    opportunities_out = crm.kept_aside(crm_legacy.OPPORTUNITIES)
    known_companies = {c.id for c in sp.crm.companies} - companies_out
    known_opportunities = {o.id for o in sp.crm.opportunities} - opportunities_out
    aside, proposals = [], []
    for p in sp.proposals:
        if p.opportunity_id not in known_opportunities or p.company_id not in known_companies:
            aside.append(commercial_legacy.Aside("commercial.proposals", p.id, "its opportunity was not imported"))
        else:
            proposals.append(p)
    agreements = []
    for a in sp.agreements:
        if a.company_id not in known_companies:
            aside.append(commercial_legacy.Aside("commercial.agreements", a.id, "its company was not imported"))
            continue
        if a.opportunity_id is not None and a.opportunity_id not in known_opportunities:
            a = replace(a, opportunity_id=None)
        agreements.append(a)
    return commercial_legacy.Records(sp.services, tuple(proposals), tuple(agreements)), aside
