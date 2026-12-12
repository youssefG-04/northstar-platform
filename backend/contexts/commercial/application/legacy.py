"""Commercial records from the legacy platform (FR-MIG-01; ADR-0051), loaded as they were into a new organization:
services, proposals with their versions and lines, and agreements with their current version and lines.

Proposals and agreements take numbers from the legal entity's series (PR, AG) in the order they were created, every
version of a proposal sharing its first version's number. Totals are priced as Northstar prices them
(domain/pricing.py); a legacy proposal discount is spread over its lines so the total stays the legacy one. Legacy
lines carry no tax code: they are imported without tax for finance to confirm. An agreement's billing schedule is
loaded after the legacy invoices (part 5d), settled against them so nothing is billed twice. The importer
(contexts.migration) calls it inside the organization's tenant context, after the CRM, and audits the import.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from django.db.models import Sum

from contexts.finance.application import setup as finance
from contexts.org.application import queries as org
from kernel import clock
from kernel.ids import uuid7

from ..domain.pricing import LineInput, LineTotals, half_up, price_line, total
from ..domain.states import AGREEMENT_STATUSES, AGREEMENT_TYPES, PROPOSAL_STATUSES, UNITS
from ..infrastructure.models import (
    Agreement,
    AgreementLine,
    AgreementVersion,
    BillingItem,
    Proposal,
    ProposalLine,
    Service,
)

PROPOSALS, AGREEMENTS = "commercial.proposals", "commercial.agreements"


@dataclass(frozen=True)
class ServiceIn:
    id: uuid.UUID
    name_en: str
    description_en: str
    unit: str
    active: bool


@dataclass(frozen=True)
class LineIn:
    id: uuid.UUID
    service_id: uuid.UUID | None
    description_en: str
    quantity: Decimal
    unit_price_minor: int


@dataclass(frozen=True)
class ProposalIn:
    id: uuid.UUID
    version: int
    parent_id: uuid.UUID | None
    opportunity_id: uuid.UUID
    company_id: uuid.UUID
    contact_id: uuid.UUID | None
    legal_entity_id: uuid.UUID
    currency: str
    title: str
    status: str
    issue_date: date
    valid_until: date
    terms_en: str
    discount_bp: int
    owner_id: uuid.UUID
    lines: tuple[LineIn, ...]
    created_at: datetime | None = None


@dataclass(frozen=True)
class AgreementIn:
    id: uuid.UUID
    name: str
    company_id: uuid.UUID
    legal_entity_id: uuid.UUID
    opportunity_id: uuid.UUID | None
    proposal_id: uuid.UUID | None
    kind: str
    currency: str
    status: str
    start_date: date
    end_date: date | None
    renewal_notice_days: int
    terms_en: str
    value_minor: int
    owner_id: uuid.UUID
    created_at: datetime | None = None


@dataclass(frozen=True)
class Records:
    services: tuple[ServiceIn, ...] = ()
    proposals: tuple[ProposalIn, ...] = ()
    agreements: tuple[AgreementIn, ...] = ()


@dataclass(frozen=True)
class Aside:
    entity: str
    id: uuid.UUID
    reason: str


@dataclass
class Loaded:
    counts: dict[str, int] = field(default_factory=dict)
    aside: list[Aside] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    converted: dict[uuid.UUID, tuple[uuid.UUID, datetime]] = field(default_factory=dict)  # opportunity -> agreement


def _priced(lines: Sequence[LineIn], discount_bp: int) -> list[LineTotals]:
    """Each line priced, with a document discount spread over the lines so the discount is the document's."""
    plain = [price_line(LineInput(li.quantity, li.unit_price_minor, 0, 0)) for li in lines]
    gross = sum(p.gross_minor for p in plain)
    if not gross or not discount_bp:
        return plain
    discount = gross - half_up(Decimal(gross) * (10_000 - discount_bp) / 10_000)  # the legacy total, rounded once
    priced, given = [], 0
    for i, p in enumerate(plain):
        share = discount - given if i == len(plain) - 1 else half_up(Decimal(discount) * p.gross_minor / gross)
        given += share
        priced.append(LineTotals(p.gross_minor, share, p.gross_minor - share, 0, p.gross_minor - share))
    return priced


def load(records: Records, *, by: uuid.UUID) -> Loaded:
    out = Loaded()
    now = clock.now()
    units: dict[uuid.UUID, str] = {}
    for s in records.services:
        unit = s.unit if s.unit in UNITS else "item"
        units[s.id] = unit
        Service(id=s.id, name_en=s.name_en.strip()[:200], description_en=s.description_en, unit=unit,
                archived_at=None if s.active else now).save(force_insert=True)  # fmt: skip
    owners = {p.owner_id for p in records.proposals} | {a.owner_id for a in records.agreements}
    homes = org.home_units(list(owners))

    numbers: dict[uuid.UUID, str] = {}
    proposals: dict[uuid.UUID, ProposalIn] = {}
    totals_of: dict[uuid.UUID, int] = {}
    ordered = sorted(records.proposals, key=lambda p: (p.version, p.created_at or now, str(p.id)))
    for p in ordered:
        try:
            if not p.lines:
                raise ValueError("no lines")
            priced = _priced(p.lines, p.discount_bp)
        except (ValueError, ZeroDivisionError) as error:
            out.aside.append(Aside(PROPOSALS, p.id, f"cannot be priced: {error}"))
            continue
        parent = p.parent_id if p.parent_id in numbers else None
        if p.parent_id and parent is None:
            out.notes.append(f"proposal {p.title!r} version {p.version}: its earlier version is missing; numbered "
                             "on its own")  # fmt: skip
        number = numbers[parent] if parent else finance.next_number(p.legal_entity_id, "PR", p.issue_date)
        numbers[p.id] = number
        doc = total(priced, [0] * len(priced))
        Proposal(
            id=p.id, number=number, version=p.version if parent else 1, parent_id=parent,
            opportunity_id=p.opportunity_id, company_id=p.company_id, contact_id=p.contact_id,
            legal_entity_id=p.legal_entity_id, currency=p.currency,
            title=p.title.strip()[:200], status=p.status if p.status in PROPOSAL_STATUSES else "draft",
            issue_date=p.issue_date, valid_until=max(p.valid_until, p.issue_date), terms_en=p.terms_en,
            gross_minor=doc.gross_minor, discount_minor=doc.discount_minor, tax_minor=0, total_minor=doc.total_minor,
            effective_discount_bp=doc.effective_discount_bp, owner_id=p.owner_id,
            owning_unit_id=homes.get(p.owner_id), author_id=p.owner_id, created_at=p.created_at or now,
            updated_at=p.created_at or now,
        ).save(force_insert=True)  # fmt: skip
        ProposalLine.objects.bulk_create([
            ProposalLine(
                id=li.id, proposal_id=p.id, position=i, service_id=li.service_id,
                description_en=li.description_en[:500],
                unit=units.get(li.service_id, "item") if li.service_id else "item", quantity=li.quantity,
                unit_price_minor=li.unit_price_minor, discount_bp=p.discount_bp, gross_minor=t.gross_minor,
                discount_minor=t.discount_minor, total_minor=t.total_minor,
            )
            for i, (li, t) in enumerate(zip(p.lines, priced, strict=True))
        ])  # fmt: skip
        proposals[p.id] = p
        totals_of[p.id] = doc.total_minor

    used_proposals: set[uuid.UUID] = set()
    used_opportunities: set[uuid.UUID] = set()
    count = 0
    for a in sorted(records.agreements, key=lambda a: (a.created_at or now, str(a.id))):
        if a.kind not in AGREEMENT_TYPES or a.status not in AGREEMENT_STATUSES or a.value_minor < 0:
            out.aside.append(Aside(AGREEMENTS, a.id, f"type {a.kind!r}, status {a.status!r} or value is not valid"))
            continue
        proposal_id = a.proposal_id if a.proposal_id in proposals and a.proposal_id not in used_proposals else None
        opportunity_id = a.opportunity_id if a.opportunity_id not in used_opportunities else None
        if a.opportunity_id and opportunity_id is None:
            out.notes.append(f"agreement {a.name!r}: its opportunity already has an agreement; the link was removed")
        end = a.end_date if a.end_date is None or a.end_date >= a.start_date else None
        if end is None and a.end_date is not None:
            out.notes.append(f"agreement {a.name!r} ended before it started: imported without an end date")
        lines: list[tuple[LineIn, LineTotals, int]]
        source = proposals.get(proposal_id) if proposal_id else None
        if source is not None and totals_of[source.id] == a.value_minor:
            priced = _priced(source.lines, source.discount_bp)
            lines = [(li, t, source.discount_bp) for li, t in zip(source.lines, priced, strict=True)]
        else:
            only = LineIn(uuid7(), None, a.name[:500], Decimal(1), a.value_minor)
            lines = [(only, LineTotals(a.value_minor, 0, a.value_minor, 0, a.value_minor), 0)]
        doc = total([t for _, t, _ in lines], [0] * len(lines))
        number = finance.next_number(a.legal_entity_id, "AG", a.start_date)
        agreement = Agreement(
            id=a.id, number=number, name=a.name.strip()[:200], company_id=a.company_id,
            legal_entity_id=a.legal_entity_id, opportunity_id=opportunity_id, proposal_id=proposal_id, kind=a.kind,
            currency=a.currency, status=a.status, owner_id=a.owner_id, owning_unit_id=homes.get(a.owner_id),
            created_by_id=by, created_at=a.created_at or now, updated_at=a.created_at or now,
        )  # fmt: skip
        agreement.save(force_insert=True)
        approved = a.status != "draft"
        version = AgreementVersion(
            agreement=agreement, number=1, status="approved" if approved else "draft", start_date=a.start_date,
            end_date=end, renewal_notice_days=a.renewal_notice_days, terms_en=a.terms_en,
            gross_minor=doc.gross_minor, discount_minor=doc.discount_minor, tax_minor=0, total_minor=doc.total_minor,
            approved_by_id=by if approved else None, approved_at=(a.created_at or now) if approved else None,
            created_at=a.created_at or now,
        )  # fmt: skip
        version.save(force_insert=True)
        AgreementLine.objects.bulk_create([
            AgreementLine(
                version=version, position=i, service_id=li.service_id, description_en=li.description_en[:500],
                unit=units.get(li.service_id, "item") if li.service_id else "item", quantity=li.quantity,
                unit_price_minor=li.unit_price_minor, discount_bp=bp, gross_minor=t.gross_minor,
                discount_minor=t.discount_minor, total_minor=t.total_minor,
            )
            for i, (li, t, bp) in enumerate(lines)
        ])  # fmt: skip
        if proposal_id:
            used_proposals.add(proposal_id)
        if opportunity_id:
            used_opportunities.add(opportunity_id)
            out.converted[opportunity_id] = (a.id, a.created_at or now)
        count += 1
    out.counts = {"services": len(records.services), "proposals": len(proposals), "agreements": count}
    return out


@dataclass(frozen=True)
class Totals:
    counts: dict[str, int]  # records by interchange entity
    agreement_value: dict[str, int]  # by currency: each agreement's current version
    proposal_totals: dict[uuid.UUID, int]


def totals() -> Totals:
    """For the post-load reconciliation."""
    by_currency: dict[str, int] = defaultdict(int)
    for a in Agreement.objects.all():
        current = AgreementVersion.objects.get(agreement_id=a.id, number=a.current_version)
        by_currency[a.currency] += current.total_minor
    counts = {
        "commercial.services": Service.objects.count(), PROPOSALS: Proposal.objects.count(),
        "commercial.proposal_lines": ProposalLine.objects.count(), AGREEMENTS: Agreement.objects.count(),
    }  # fmt: skip
    return Totals(counts, dict(by_currency), dict(Proposal.objects.values_list("id", "total_minor")))


def numbers() -> dict[uuid.UUID, str]:
    """The imported agreements and their numbers."""
    return dict(Agreement.objects.values_list("id", "number"))


# billing schedules (part 5d) ------------------------------------------------------------------------------------------

SCHEDULE = "commercial.billing_schedule_items"
_AT_START = ("approv", "sign", "start", "advance", "upfront", "kick", "deposit")  # due when the agreement starts


@dataclass(frozen=True)
class ScheduleItemIn:
    id: uuid.UUID
    agreement_id: uuid.UUID
    sequence: int
    amount_minor: int
    percent: int | None
    trigger: str


@dataclass(frozen=True)
class Schedule:
    """One agreement's imported billing schedule, for the review queue."""

    agreement_id: uuid.UUID
    number: str
    currency: str
    items: int
    settled: int
    open_minor: int


@dataclass
class ScheduleLoaded:
    count: int = 0
    aside: list[Aside] = field(default_factory=list)
    schedules: list[Schedule] = field(default_factory=list)


def load_schedule(
    items: Sequence[ScheduleItemIn], *, billed: Mapping[uuid.UUID, Sequence[tuple[uuid.UUID, int]]]
) -> ScheduleLoaded:
    """Each agreement's legacy billing schedule on its current version, due on the agreement's dates: at its start
    for a trigger like "approval", at its end (or start, when open-ended) otherwise. `billed`: the agreement's imported
    issued invoices in issue order (id, total). An item they cover in full, in sequence, is settled by the invoice
    that covers it, so it is never billed again; every other item is open, for finance to confirm."""
    out = ScheduleLoaded()
    by_agreement: dict[uuid.UUID, list[ScheduleItemIn]] = defaultdict(list)
    for item in items:
        by_agreement[item.agreement_id].append(item)
    agreements = Agreement.objects.in_bulk(list(by_agreement))
    rows = []
    for agreement_id, listed in by_agreement.items():
        agreement = agreements.get(agreement_id)
        if agreement is None:
            out.aside.extend(Aside(SCHEDULE, i.id, "its agreement was not imported") for i in listed)
            continue
        version = AgreementVersion.objects.get(agreement_id=agreement_id, number=agreement.current_version)
        invoices = list(billed.get(agreement_id, ()))
        covered = sum(total for _, total in invoices)
        running = settled = open_minor = count = 0
        for i in sorted(listed, key=lambda i: (i.sequence, str(i.id))):
            if i.amount_minor < 0:
                out.aside.append(Aside(SCHEDULE, i.id, f"amount {i.amount_minor} is not valid"))
                continue
            running += i.amount_minor
            ref = None
            if running <= covered:  # the invoice whose running total reaches this item's end
                reached = 0
                for invoice_id, total_minor in invoices:
                    reached += total_minor
                    if reached >= running:
                        ref = invoice_id
                        break
            at_start = any(word in i.trigger.lower() for word in _AT_START)
            due = version.start_date if at_start or version.end_date is None else version.end_date
            share = f"{i.percent}% " if i.percent is not None else ""
            rows.append(BillingItem(
                id=i.id, version=version, due_date=due, amount_minor=i.amount_minor, billed_ref=ref,
                description=f"{share}on {i.trigger.strip() or 'the legacy schedule'}"[:300],
            ))  # fmt: skip
            settled += ref is not None
            open_minor += 0 if ref else i.amount_minor
            count += 1
        out.count += count
        if count:
            out.schedules.append(
                Schedule(agreement_id, agreement.number, agreement.currency, count, settled, open_minor)
            )
    BillingItem.objects.bulk_create(rows, batch_size=1000)
    return out


def schedule_totals() -> dict[str, int]:
    """For the post-load reconciliation: each agreement's billing schedule total, by agreement id."""
    rows = BillingItem.objects.values("version__agreement_id").annotate(total=Sum("amount_minor"))
    return {str(r["version__agreement_id"]): int(r["total"]) for r in rows}


def schedule_present(ids: Iterable[uuid.UUID]) -> int:
    return BillingItem.objects.filter(id__in=list(ids)).count()
