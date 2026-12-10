"""Payments and what clients owe (FR-FIN-06; S-53). A payment settles one or more invoices of its client, in its
currency; what is left is the client's credit, to allocate later. L-14: never more than an invoice's balance, and the
same transfer is recorded once."""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Sum

from contexts.crm.application import companies as crm
from contexts.finance.application import setup as finance
from contexts.iam.policy import Actor, can, scope_filter
from kernel import audit, clock, outbox
from kernel.problems import Problem

from ..infrastructure.models import Allocation, Invoice, Payment
from ..policies import PAYMENTS, PAYMENTS_READ
from .balances import settled, with_owed
from .invoices import invalid

BUCKETS = (0, 30, 60, 90)  # days late: not due, 1-30, 31-60, 61-90, more


@dataclass(frozen=True)
class AllocationView:
    invoice_id: uuid.UUID
    number: str
    amount_minor: int


@dataclass(frozen=True)
class PaymentView:
    id: uuid.UUID
    legal_entity_id: uuid.UUID
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    currency: str
    amount_minor: int
    left_minor: int  # the client's credit
    received_on: date
    method: str
    reference: str
    note: str
    void_reason: str
    version: int
    allocations: list[AllocationView]
    can_manage: bool


def _views(actor: Actor, payments: Sequence[Payment]) -> list[PaymentView]:
    parts: dict[uuid.UUID, list[AllocationView]] = defaultdict(list)
    rows = Allocation.objects.filter(payment__in=payments).select_related("invoice").order_by("invoice__due_date", "id")
    for a in rows:
        parts[a.payment_id].append(AllocationView(a.invoice_id, a.invoice.number, a.amount_minor))
    manage = can(actor, PAYMENTS)
    return [PaymentView(
        p.id, p.legal_entity_id, p.company_id, p.company.name_en, p.company.name_ar, p.currency, p.amount_minor,
        0 if p.void_reason else p.amount_minor - sum(a.amount_minor for a in parts[p.id]), p.received_on, p.method,
        p.reference, p.note, p.void_reason, p.version, parts[p.id], manage and not p.void_reason,
    ) for p in payments]  # fmt: skip


def list_payments(actor: Actor, *, company_id: uuid.UUID | None = None) -> list[PaymentView]:
    rows = Payment.objects.filter(scope_filter(actor, PAYMENTS_READ, Payment)).select_related("company")
    if company_id:
        rows = rows.filter(company_id=company_id)
    return _views(actor, list(rows.order_by("-received_on", "-id")[:500]))


def get_payment(actor: Actor, payment_id: uuid.UUID) -> PaymentView:
    rows = Payment.objects.filter(scope_filter(actor, PAYMENTS_READ, Payment), id=payment_id)
    found = list(rows.select_related("company"))
    if not found:
        raise Problem("not_found")
    return _views(actor, found)[0]


def _locked(actor: Actor, payment_id: uuid.UUID, lock: int | None) -> Payment:
    rows = Payment.objects.filter(scope_filter(actor, PAYMENTS, Payment), id=payment_id)
    payment = rows.select_for_update(of=("self",)).first()
    if payment is None:
        raise Problem("not_found")
    if lock is None:
        raise Problem("conflict.precondition_required")
    if lock != payment.version:
        raise Problem("conflict.version_mismatch")
    if payment.void_reason:
        raise Problem("state.invalid_transition", "This payment was cancelled.")
    return payment


def _account(row: Invoice | Payment) -> tuple[uuid.UUID, uuid.UUID, str]:
    return row.company_id, row.legal_entity_id, row.currency


def _allocate(payment: Payment, wanted: Sequence[Mapping[str, Any]]) -> None:
    """Replace the payment's allocations. Its invoices stay locked until the transaction ends (L-14)."""
    before = set(payment.allocations.values_list("invoice_id", flat=True))
    ids = [w["invoice_id"] for w in wanted]
    if len(set(ids)) != len(ids):
        raise invalid(("allocations", "duplicate"))
    invoices = {i.id: i for i in Invoice.objects.select_for_update().filter(id__in={*ids, *before}).order_by("id")}
    payment.allocations.all().delete()
    balances = settled(invoices)
    total = 0
    for n, w in enumerate(wanted):
        invoice, amount = invoices.get(w["invoice_id"]), int(w["amount_minor"])
        if invoice is None or invoice.status != "issued" or _account(invoice) != _account(payment):
            raise invalid((f"allocations[{n}].invoice_id", "invoice_not_payable"))
        if not 0 < amount <= invoice.total_minor - balances[invoice.id].total:
            raise Problem("validation.invalid", extra={"rule": "L-14"},
                          errors=[{"field": f"allocations[{n}].amount_minor", "code": "above_balance"}])  # fmt: skip
        total += amount
    if total > payment.amount_minor:
        raise Problem("validation.invalid", errors=[{"field": "allocations", "code": "above_payment"}],
                      extra={"rule": "L-14"})  # fmt: skip
    Allocation.objects.bulk_create(
        [Allocation(payment=payment, invoice_id=w["invoice_id"], amount_minor=int(w["amount_minor"])) for w in wanted]
    )
    if wanted:
        outbox.emit("billing.payment_allocated", {"payment_id": str(payment.id), "invoice_ids": [str(i) for i in ids]})


def record(actor: Actor, data: Mapping[str, Any]) -> PaymentView:
    entity = finance.active_entity(data.get("legal_entity_id"))
    received, reference = data["received_on"], str(data["reference"]).strip()
    errors = []
    if not crm.company_names([data["company_id"]]):
        errors.append(("company_id", "invalid_choice"))
    if not finance.CURRENCY.fullmatch(data["currency"]):
        errors.append(("currency", "invalid_currency"))
    if received > clock.now().date() + timedelta(days=1):
        errors.append(("received_on", "invalid_date"))
    if not reference:
        errors.append(("reference", "required"))
    if errors:
        raise invalid(*errors)
    payment = Payment(legal_entity_id=entity.id, company_id=data["company_id"], currency=data["currency"],
                      amount_minor=data["amount_minor"], received_on=received, method=data["method"],
                      reference=reference, note=str(data.get("note") or "").strip(),
                      created_by_id=actor.membership_id)  # fmt: skip
    with transaction.atomic():
        try:
            with transaction.atomic():
                payment.save(force_insert=True)
        except IntegrityError:
            raise Problem("validation.invalid", errors=[{"field": "reference", "code": "payment_recorded"}],
                          extra={"rule": "L-14"}) from None  # fmt: skip
        _allocate(payment, data.get("allocations") or [])
        audit.record("billing.payment.recorded", "payment", payment.id,
                     {"amount_minor": payment.amount_minor, "currency": payment.currency, "reference": reference},
                     actor_id=actor.identity_id)  # fmt: skip
    return get_payment(actor, payment.id)


@transaction.atomic
def allocate(
    actor: Actor, payment_id: uuid.UUID, wanted: Sequence[Mapping[str, Any]], *, lock: int | None
) -> PaymentView:
    payment = _locked(actor, payment_id, lock)
    _allocate(payment, wanted)
    payment.version += 1
    payment.save(update_fields=["version"])
    parts = {str(w["invoice_id"]): int(w["amount_minor"]) for w in wanted}
    audit.record("billing.payment.allocated", "payment", payment.id, {"allocations": parts},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_payment(actor, payment.id)


@transaction.atomic
def cancel(actor: Actor, payment_id: uuid.UUID, *, reason: str, lock: int | None) -> PaymentView:
    """A payment recorded by mistake (or a returned cheque): its invoices are owed again, and the record stays."""
    payment = _locked(actor, payment_id, lock)
    if not reason.strip():
        raise invalid(("reason", "required"))
    payment.allocations.all().delete()
    payment.void_reason, payment.version = reason.strip(), payment.version + 1
    payment.save(update_fields=["void_reason", "version"])
    audit.record("billing.payment.cancelled", "payment", payment.id, {"reason": payment.void_reason},
                 actor_id=actor.identity_id)  # fmt: skip
    return get_payment(actor, payment.id)


@dataclass(frozen=True)
class Received:
    currency: str
    received_on: date
    amount_minor: int


def received(actor: Actor, first: date, last: date) -> list[Received]:
    """Money received in a range, by currency and day; cancelled payments left out (dashboards: cash collected)."""
    rows = Payment.objects.filter(scope_filter(actor, PAYMENTS_READ, Payment), void_reason="",
                                  received_on__range=(first, last))  # fmt: skip
    return [
        Received(currency, day, amount)
        for currency, day, amount in rows.order_by()
        .values_list("currency", "received_on")
        .annotate(Sum("amount_minor"))
    ]


# what clients owe ---------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Receivable:
    company_id: uuid.UUID
    company_name_en: str
    company_name_ar: str
    currency: str
    buckets_minor: list[int]  # not due yet, then 1-30, 31-60, 61-90 and more than 90 days late
    owed_minor: int
    credit_minor: int  # received and not allocated yet


def receivables(actor: Actor) -> list[Receivable]:
    """Who owes what, by how late it is; one row per client and currency."""
    today = clock.now().date()
    owed: dict[tuple[uuid.UUID, str], list[int]] = defaultdict(lambda: [0] * (len(BUCKETS) + 1))
    rows = with_owed(Invoice.objects.filter(scope_filter(actor, PAYMENTS_READ, Invoice))).filter(owed__gt=0)
    for company_id, currency, due, amount in rows.values_list("company_id", "currency", "due_date", "owed"):
        late = (today - due).days
        owed[(company_id, currency)][sum(late > limit for limit in BUCKETS)] += amount
    credit: dict[tuple[uuid.UUID, str], int] = defaultdict(int)
    received = Payment.objects.filter(scope_filter(actor, PAYMENTS_READ, Payment), void_reason="")
    for company_id, currency, amount in (
        received.order_by().values_list("company_id", "currency").annotate(Sum("amount_minor"))
    ):
        credit[(company_id, currency)] += amount
    used = Allocation.objects.filter(payment__in=received).order_by()
    for company_id, currency, amount in used.values_list("payment__company_id", "payment__currency").annotate(
        Sum("amount_minor")
    ):
        credit[(company_id, currency)] -= amount
    keys = {*owed, *(k for k, v in credit.items() if v)}
    names = crm.company_names([company_id for company_id, _ in keys])
    out = [Receivable(k[0], *names.get(k[0], ("", "")), k[1], owed[k], sum(owed[k]), credit[k]) for k in keys]
    return sorted(out, key=lambda r: (r.company_name_en or r.company_name_ar, r.currency))


@dataclass(frozen=True)
class OverdueInvoice:
    """An issued invoice still owed after its due date, for the overdue-invoice automation (FR-AUT-01)."""

    id: uuid.UUID
    number: str
    company_id: uuid.UUID
    currency: str
    owed_minor: int
    due_date: date
    issued_by_id: uuid.UUID | None


def overdue_invoices(today: date) -> list[OverdueInvoice]:
    rows = with_owed(Invoice.objects.filter(due_date__lt=today)).filter(owed__gt=0).order_by("due_date", "number")
    return [OverdueInvoice(i.id, i.number, i.company_id, i.currency, i.owed, i.due_date, i.issued_by_id) for i in rows]
