"""Invoices and payments from the legacy platform (FR-MIG-01; ADR-0051), loaded as they were into a new organization.

Legacy invoices are history: each keeps its legacy number, dates and total, with one manual line and no tax (the
legacy kept no tax breakdown; finance confirms the treatment). An issued one is written as Northstar issues one, then
never changes (L-13): its exchange rate and parties frozen, no number taken from the legal entity's series, never sent
to the tax authority. A cancelled one is void and a draft stays a draft, both without a number (the legacy number is
on the line's reason). Payments come with their method unknown ("other") and their agreement in the note; an
allocation is loaded when both its payment and its issued invoice are, and what is not allocated is the client's
credit. Nothing re-runs a workflow, so the import notifies nobody. The importer (contexts.migration) calls it inside
the organization's tenant context, after the commercial records, and audits the import.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Sum

from contexts.finance.application import fx
from contexts.finance.application import setup as finance
from kernel import clock

from ..infrastructure.models import INVOICE_STATUSES, Allocation, Invoice, InvoiceLine, Payment
from .invoices import _parties

INVOICES, LINES = "finance.invoices", "finance.invoice_lines"
PAYMENTS, ALLOCATIONS = "finance.payments", "finance.payment_allocations"
REASON = "Imported from the legacy platform as it was: no tax breakdown"


@dataclass(frozen=True)
class LineIn:
    id: uuid.UUID
    description_en: str
    total_minor: int


@dataclass(frozen=True)
class InvoiceIn:
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    company_id: uuid.UUID | None
    agreement_id: uuid.UUID | None
    number: str
    status: str
    issue_date: date | None
    due_date: date | None
    currency: str
    total_minor: int
    note: str
    lines: tuple[LineIn, ...]


@dataclass(frozen=True)
class PaymentIn:
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    company_id: uuid.UUID | None
    agreement_id: uuid.UUID | None
    currency: str
    amount_minor: int
    received_on: date | None
    reference: str
    fallback_reference: str  # when the legacy one is empty
    note: str


@dataclass(frozen=True)
class AllocationIn:
    id: uuid.UUID
    payment_id: uuid.UUID
    invoice_id: uuid.UUID | None
    amount_minor: int


@dataclass(frozen=True)
class Aside:
    entity: str
    id: uuid.UUID
    reason: str


@dataclass(frozen=True)
class Billed:
    """An imported issued invoice: what the agreement's billing schedule is settled against."""

    invoice_id: uuid.UUID
    issue_date: date
    total_minor: int


@dataclass
class Loaded:
    counts: dict[str, int] = field(default_factory=dict)
    aside: list[Aside] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    billed: dict[uuid.UUID, list[Billed]] = field(default_factory=dict)  # by agreement, in issue order
    paid: dict[uuid.UUID, Counter[str]] = field(default_factory=dict)  # payments received, by agreement and currency


def _moment(day: date) -> datetime:
    return datetime.combine(day, time(12), tzinfo=UTC)


def _invoice_problem(i: InvoiceIn, companies: set[uuid.UUID], agreements: Mapping[uuid.UUID, str]) -> str:
    if i.company_id not in companies:
        return "its company was not imported"
    if i.agreement_id not in agreements:
        return "its agreement was not imported"
    if i.status not in INVOICE_STATUSES or i.total_minor < 0 or not i.currency:
        return f"status {i.status!r}, currency {i.currency!r} or total {i.total_minor} is not valid"
    if not i.lines or sum(li.total_minor for li in i.lines) != i.total_minor:
        return "its lines do not add up to its total"
    if i.status == "issued" and (not i.number.strip() or i.issue_date is None):
        return "issued without a number or an issue date"
    return ""


def _invoices(
    invoices: Sequence[InvoiceIn], *, by: uuid.UUID, companies: set[uuid.UUID], agreements: Mapping[uuid.UUID, str],
    out: Loaded,
) -> dict[uuid.UUID, Invoice]:  # fmt: skip
    now = clock.now()
    bases = {e.id: e.base_currency for e in finance.list_entities()}
    numbers: set[tuple[uuid.UUID, str]] = set()
    made: dict[uuid.UUID, Invoice] = {}
    frozen: dict[uuid.UUID, tuple[str, Decimal, str, date, int]] = {}
    lines: list[InvoiceLine] = []
    unrated = 0
    for i in sorted(invoices, key=lambda i: (i.issue_date or date.max, str(i.id))):
        problem = _invoice_problem(i, companies, agreements)
        number = i.number.strip()[:40]
        if not problem and i.status == "issued" and (i.legal_entity_id, number) in numbers:
            problem = f"a second issued invoice numbered {number!r}"
        if not problem and i.status == "issued":
            base = bases.get(i.legal_entity_id, "")
            on = i.issue_date or now.date()
            if i.currency == base:
                frozen[i.id] = (base, Decimal(1), "", on, i.total_minor)
            elif (found := fx.rate_for(i.currency, base, on)) is not None:
                frozen[i.id] = (base, found.rate, found.source, found.date,
                                fx.convert(i.total_minor, i.currency, base, found.rate))  # fmt: skip
            else:
                problem = f"no exchange rate from {i.currency} to {base} on {on}"
                unrated += 1
        if problem or i.company_id is None or i.agreement_id is None:
            out.aside.append(Aside(INVOICES, i.id, problem))
            out.aside.extend(Aside(LINES, li.id, "its invoice was kept aside") for li in i.lines)
            continue
        if i.status == "issued":
            numbers.add((i.legal_entity_id, number))
        issued = i.issue_date or now.date()
        due = i.due_date or issued + timedelta(days=30)
        made[i.id] = Invoice(
            id=i.id, legal_entity_id=i.legal_entity_id, company_id=i.company_id, agreement_id=i.agreement_id,
            currency=i.currency, status="void" if i.status == "void" else "draft",
            payment_terms_days=min(max((due - issued).days, 0), 365),
            issue_date=None if i.status == "draft" else i.issue_date,
            due_date=None if i.status == "draft" else i.due_date, net_minor=i.total_minor, tax_minor=0,
            total_minor=i.total_minor, edited_by_id=by, created_by_id=by, created_at=_moment(issued), updated_at=now,
        )  # fmt: skip
        legacy = [REASON, f"legacy number {number}" if number and i.status != "issued" else "", i.note.strip()]
        reason = "; ".join(t for t in legacy if t)[:300]
        for n, li in enumerate(i.lines):
            lines.append(InvoiceLine(
                id=li.id, invoice_id=i.id, position=n, kind="manual", reason=reason,
                description_en=li.description_en.strip()[:500] or "Legacy invoice", quantity=Decimal(1),
                unit_price_minor=li.total_minor, net_minor=li.total_minor, tax_minor=0, total_minor=li.total_minor,
            ))  # fmt: skip
    Invoice.objects.bulk_create(made.values(), batch_size=1000)
    InvoiceLine.objects.bulk_create(lines, batch_size=1000)
    # issued as Northstar issues one: amounts, rate and parties frozen once the lines are in (L-13, N-7)
    issued_rows = list(Invoice.objects.select_related("legal_entity", "company").filter(id__in=list(frozen)))
    source = {i.id: i for i in invoices}
    for invoice in issued_rows:
        i = source[invoice.id]
        base, rate, fx_source, fx_date, base_total = frozen[invoice.id]
        invoice.status, invoice.number = "issued", i.number.strip()[:40]
        invoice.base_currency, invoice.fx_rate, invoice.fx_source = base, rate, fx_source
        invoice.fx_date, invoice.base_total_minor = fx_date, base_total
        invoice.parties = _parties(invoice)  # issued by nobody in Northstar
        invoice.issued_at = _moment(invoice.issue_date)  # type: ignore[arg-type]
        made[invoice.id] = invoice
        out.billed.setdefault(invoice.agreement_id, []).append(
            Billed(invoice.id, invoice.issue_date, invoice.total_minor)  # type: ignore[arg-type]
        )
    Invoice.objects.bulk_update(
        issued_rows, ["status", "number", "base_currency", "fx_rate", "fx_source", "fx_date", "base_total_minor",
                      "parties", "issued_at"], batch_size=500,
    )  # fmt: skip
    statuses = Counter(inv.status for inv in made.values())
    out.counts |= {"invoices": len(made), "invoice_lines": len(lines)}
    if made:
        out.notes.append(
            f"{statuses['issued']} issued, {statuses['draft']} draft and {statuses['void']} void legacy invoices were "
            "imported as they were, with no tax and never sent to the tax authority: confirm their tax treatment"
        )
    if unrated:
        out.notes.append(f"{unrated} legacy invoices in a foreign currency had no exchange rate on their issue date: "
                         "kept aside; add the rate and import them again")  # fmt: skip
    return made


def _payments(
    payments: Sequence[PaymentIn], *, by: uuid.UUID, companies: set[uuid.UUID], agreements: Mapping[uuid.UUID, str],
    out: Loaded,
) -> dict[uuid.UUID, Payment]:  # fmt: skip
    now = clock.now()
    references: set[tuple[uuid.UUID, str]] = set()
    made: dict[uuid.UUID, Payment] = {}
    renamed = given = 0
    for p in sorted(payments, key=lambda p: (p.received_on or date.max, str(p.id))):
        if p.company_id not in companies:
            out.aside.append(Aside(PAYMENTS, p.id, "its company was not imported"))
            continue
        if p.amount_minor <= 0 or not p.currency or p.received_on is None:
            out.aside.append(Aside(PAYMENTS, p.id, f"amount {p.amount_minor}, currency or date is not valid"))
            continue
        reference = p.reference.strip()[:76]
        if not reference:
            reference, given = p.fallback_reference[:76], given + 1
        if (p.company_id, reference) in references:
            n = 2
            while (p.company_id, f"{reference} ({n})") in references:
                n += 1
            reference, renamed = f"{reference} ({n})", renamed + 1
        references.add((p.company_id, reference))
        agreement = agreements.get(p.agreement_id) if p.agreement_id else None
        note = "; ".join(t for t in (p.note.strip(), f"agreement {agreement}" if agreement else "") if t)
        made[p.id] = Payment(
            id=p.id, legal_entity_id=p.legal_entity_id, company_id=p.company_id, currency=p.currency,
            amount_minor=p.amount_minor, received_on=p.received_on, method="other", reference=reference,
            note=note[:300], created_by_id=by, created_at=now,
        )  # fmt: skip
        if agreement:
            out.paid.setdefault(p.agreement_id, Counter())[p.currency] += p.amount_minor  # type: ignore[arg-type]
    Payment.objects.bulk_create(made.values(), batch_size=1000)
    out.counts["payments"] = len(made)
    if made:
        out.notes.append(f"{len(made)} legacy payments were imported with the method 'other': the legacy did not "
                         "record how they were paid")  # fmt: skip
    if given:
        out.notes.append(f"{given} legacy payments had no reference: given their legacy id")
    if renamed:
        out.notes.append(f"{renamed} legacy payments repeated another payment's reference for the same client: "
                         "numbered (2), (3)…")  # fmt: skip
    return made


def _allocations(
    allocations: Sequence[AllocationIn], invoices: Mapping[uuid.UUID, Invoice], payments: Mapping[uuid.UUID, Payment],
    out: Loaded,
) -> None:  # fmt: skip
    owed = {i.id: i.total_minor for i in invoices.values() if i.status == "issued"}
    left = {p.id: p.amount_minor for p in payments.values()}
    rows = []
    for a in allocations:
        payment, invoice = payments.get(a.payment_id), invoices.get(a.invoice_id) if a.invoice_id else None
        if payment is None or invoice is None:
            out.aside.append(Aside(ALLOCATIONS, a.id, "its payment or invoice was not imported"))
            continue
        if invoice.status != "issued" or invoice.currency != payment.currency:
            out.aside.append(Aside(ALLOCATIONS, a.id, f"its invoice is {invoice.status} or in another currency"))
            continue
        if not 0 < a.amount_minor <= min(owed[invoice.id], left[payment.id]):
            out.aside.append(Aside(ALLOCATIONS, a.id, "more than its invoice is owed or its payment has left"))
            continue
        owed[invoice.id] -= a.amount_minor
        left[payment.id] -= a.amount_minor
        rows.append(Allocation(id=a.id, payment_id=payment.id, invoice_id=invoice.id, amount_minor=a.amount_minor))
    Allocation.objects.bulk_create(rows, batch_size=1000)
    out.counts["payment_allocations"] = len(rows)
    unpaid = sum(1 for v in owed.values() if v)
    if unpaid:
        out.notes.append(f"{unpaid} imported issued invoices are not, or not fully, settled by an allocation: they "
                         "show as owed, and overdue past their due date; allocate client credit to them in "
                         "Payments")  # fmt: skip
    if any(left.values()):
        out.notes.append(f"{sum(1 for v in left.values() if v)} imported payments are not, or not fully, allocated "
                         "to an invoice: what is left is their client's credit")  # fmt: skip


def load(
    invoices: Sequence[InvoiceIn], payments: Sequence[PaymentIn], allocations: Sequence[AllocationIn], *,
    by: uuid.UUID, companies: set[uuid.UUID], agreements: Mapping[uuid.UUID, str],
) -> Loaded:  # fmt: skip
    """`companies`: the imported clients; `agreements`: the imported agreements and their numbers."""
    out = Loaded()
    made = _invoices(invoices, by=by, companies=companies, agreements=agreements, out=out)
    received = _payments(payments, by=by, companies=companies, agreements=agreements, out=out)
    _allocations(allocations, made, received, out)
    for billed in out.billed.values():
        billed.sort(key=lambda b: (b.issue_date, str(b.invoice_id)))
    return out


def present(ids: Mapping[str, Iterable[uuid.UUID]]) -> dict[str, int]:
    """For the post-load reconciliation: how many of these legacy records are in Northstar, by interchange entity."""
    models = {INVOICES: Invoice, LINES: InvoiceLine, PAYMENTS: Payment, ALLOCATIONS: Allocation}
    return {e: models[e].objects.filter(id__in=list(wanted)).count() for e, wanted in ids.items() if e in models}


def totals() -> tuple[dict[str, int], dict[str, int]]:
    """Payments and invoices (every status) by currency, for the post-load reconciliation."""
    paid: dict[str, int] = defaultdict(int)
    for row in Payment.objects.values("currency").annotate(total=Sum("amount_minor")):
        paid[row["currency"]] += int(row["total"])
    invoiced: dict[str, int] = defaultdict(int)
    for row in Invoice.objects.values("currency").annotate(total=Sum("total_minor")):
        invoiced[row["currency"]] += int(row["total"])
    return dict(paid), dict(invoiced)
