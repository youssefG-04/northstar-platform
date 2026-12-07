"""What agreements bill, for invoicing (S1.7). The billing context reads it here and marks what it invoiced; nothing
else in an agreement changes by being billed.

Callers hold the agreements' rows (`lock_agreements`) while they mark items, as applying a change order does, so an
item copied to a new version never loses its mark.
"""

import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.db.models import Q

from ..domain.retainer import rollover
from ..infrastructure.models import Agreement, AgreementLine, AgreementVersion, BillingItem

__all__ = [
    "Allowance", "BillableAgreement", "RetainerTerms", "ScheduleItem", "agreement_refs", "billable_agreements",
    "billable_ids", "lock_agreements", "mark_billed", "release", "rollover",
]  # fmt: skip
BILLABLE_STATUSES = ("approved", "active", "ended", "terminated")


@dataclass(frozen=True)
class ScheduleItem:
    id: uuid.UUID
    due_date: date
    description: str
    amount_minor: int  # including tax


@dataclass(frozen=True)
class Allowance:
    since: date  # the version's approval
    hours: Decimal


@dataclass(frozen=True)
class RetainerTerms:
    fee_minor: int
    rollover_rule: str
    rollover_cap: Decimal | None
    overage_rate_minor: int | None
    allowances: Sequence[Allowance]


@dataclass(frozen=True)
class BillableAgreement:
    id: uuid.UUID
    number: str
    name: str
    kind: str
    status: str
    company_id: uuid.UUID
    legal_entity_id: uuid.UUID
    currency: str
    payment_terms_days: int
    start_date: date
    end_date: date | None  # None while it renews itself
    tax_weights: dict[uuid.UUID | None, int]  # tax code -> its part of the agreement's total
    items: Sequence[ScheduleItem]  # not billed yet
    retainer: RetainerTerms | None


def lock_agreements(ids: Iterable[uuid.UUID]) -> None:
    list(Agreement.objects.select_for_update().filter(id__in=set(ids)).order_by("id").values_list("id", flat=True))


def billable_ids(
    legal_entity_id: uuid.UUID, kinds: Collection[str] = (), company_ids: Collection[uuid.UUID] = ()
) -> list[uuid.UUID]:
    rows = Agreement.objects.filter(legal_entity_id=legal_entity_id, status__in=BILLABLE_STATUSES)
    if kinds:
        rows = rows.filter(kind__in=kinds)
    if company_ids:
        rows = rows.filter(company_id__in=company_ids)
    return list(rows.values_list("id", flat=True))


def billable_agreements(ids: Collection[uuid.UUID]) -> list[BillableAgreement]:
    """The agreements that may be invoiced (L-13), with their current terms. Four queries for any number of them."""
    agreements = list(Agreement.objects.filter(id__in=ids, status__in=BILLABLE_STATUSES).order_by("number"))
    versions = AgreementVersion.objects.filter(
        Q(approved_at__isnull=False), agreement__in=agreements, status__in=("approved", "superseded")
    ).order_by("number")
    history: dict[uuid.UUID, list[AgreementVersion]] = {}
    for version in versions:
        history.setdefault(version.agreement_id, []).append(version)
    current = {v.agreement_id: v for rows in history.values() for v in rows if v.status == "approved"}
    lines: dict[uuid.UUID, list[AgreementLine]] = {}
    for line in AgreementLine.objects.filter(version__in=[v.id for rows in history.values() for v in rows]):
        lines.setdefault(line.version_id, []).append(line)
    items: dict[uuid.UUID, list[ScheduleItem]] = {}
    for item in BillingItem.objects.filter(
        version__in=[v.id for v in current.values()], billed_ref__isnull=True, amount_minor__gt=0
    ).order_by("due_date", "id"):
        items.setdefault(item.version_id, []).append(
            ScheduleItem(item.id, item.due_date, item.description, item.amount_minor)
        )
    out = []
    for a in agreements:
        v = current.get(a.id)
        if v is None:
            continue
        weights: dict[uuid.UUID | None, int] = {}
        for line in lines.get(v.id, []):
            weights[line.tax_code_id] = weights.get(line.tax_code_id, 0) + line.total_minor
        retainer = None
        if a.kind == "retainer" and v.retainer_fee_minor:
            retainer = RetainerTerms(
                v.retainer_fee_minor, v.rollover_rule, v.rollover_cap, v.overage_rate_minor,
                [Allowance(old.approved_at.date(), _hours(lines.get(old.id, [])))
                 for old in history[a.id] if old.approved_at],
            )  # fmt: skip
        renews = v.auto_renew and a.status in ("approved", "active")
        out.append(BillableAgreement(
            a.id, a.number, a.name, a.kind, a.status, a.company_id, a.legal_entity_id, a.currency,
            v.payment_terms_days, v.start_date, None if renews else v.end_date, weights, items.get(v.id, []), retainer,
        ))  # fmt: skip
    return out


def _hours(lines: Iterable[AgreementLine]) -> Decimal:
    return sum((li.quantity for li in lines if li.allowance and li.unit == "hour"), Decimal(0))


def mark_billed(item_ids: Collection[uuid.UUID], ref: uuid.UUID) -> bool:
    """False when one of them was billed meanwhile."""
    return BillingItem.objects.filter(id__in=item_ids, billed_ref__isnull=True).update(billed_ref=ref) == len(item_ids)


def release(refs: Iterable[uuid.UUID]) -> None:
    BillingItem.objects.filter(billed_ref__in=set(refs)).update(billed_ref=None)


@dataclass(frozen=True)
class AgreementRef:
    number: str
    name: str
    company_id: uuid.UUID


def agreement_refs(ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, AgreementRef]:
    return {a.id: AgreementRef(a.number, a.name, a.company_id) for a in Agreement.objects.filter(id__in=set(ids))}
