"""Invoices and the statement in the client portal (FR-POR-03). Only invoices that were sent to the client are shown
(SOD-8), so registration with the tax authority has accepted them (N-8)."""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Literal

from django.db.models import QuerySet, Sum

from kernel import clock
from kernel.problems import Problem

from ..infrastructure.models import Allocation, CreditNote, Invoice, Payment
from .balances import settled
from .documents import Language, _pdf


@dataclass(frozen=True)
class ClientInvoice:
    id: uuid.UUID
    number: str
    seller_name_en: str
    seller_name_ar: str
    issue_date: date
    due_date: date
    currency: str
    total_minor: int
    paid_minor: int
    credited_minor: int
    owed_minor: int
    status: Literal["paid", "due", "overdue"]


@dataclass(frozen=True)
class StatementLine:
    kind: Literal["invoice", "payment", "credit_note"]
    on: date
    reference: str
    amount_minor: int  # what it adds to what is owed
    balance_minor: int


@dataclass(frozen=True)
class Statement:
    currency: str
    owed_minor: int
    overdue_minor: int
    lines: list[StatementLine]


def _sent(company_id: uuid.UUID) -> QuerySet[Invoice]:
    return Invoice.objects.filter(company_id=company_id, status="issued", sent_at__isnull=False)


def invoices(company_id: uuid.UUID) -> list[ClientInvoice]:
    today, found = clock.now().date(), list(_sent(company_id).order_by("-issue_date", "-number"))
    paid = settled(i.id for i in found)
    out = []
    for i in found:
        assert i.issue_date is not None  # issued invoices have both dates (database check)
        assert i.due_date is not None
        s, seller = paid[i.id], i.parties["seller"]
        owed = i.total_minor - s.total
        out.append(ClientInvoice(
            i.id, i.number, seller.get("name_en", ""), seller.get("name_ar", ""), i.issue_date, i.due_date, i.currency,
            i.total_minor, s.paid_minor, s.credited_minor, owed,
            "paid" if not owed else "overdue" if i.due_date < today else "due",
        ))  # fmt: skip
    return out


def invoice_pdf(company_id: uuid.UUID, invoice_id: uuid.UUID, lang: Language) -> tuple[str, bytes]:
    invoice = _sent(company_id).filter(id=invoice_id).first()
    if invoice is None:
        raise Problem("not_found")
    return _pdf(invoice, lang)


def statements(company_id: uuid.UUID) -> list[Statement]:
    """Everything that changed what the client owes, by currency, with the running balance. A payment counts whole, so
    money received in advance shows as credit."""
    sent, found = _sent(company_id), invoices(company_id)
    entries: dict[str, list[tuple[date, int, str, str, int]]] = defaultdict(list)
    for i in found:
        entries[i.currency].append((i.issue_date, 0, "invoice", i.number, i.total_minor))
    credits = CreditNote.objects.filter(invoice__in=sent)
    for currency, on, number, total in credits.values_list("invoice__currency", "issue_date", "number", "total_minor"):
        entries[currency].append((on, 1, "credit_note", number, -total))
    received = Payment.objects.filter(company_id=company_id, void_reason="")
    unsent = dict(  # money for an invoice the client has not been sent belongs with that invoice
        Allocation.objects.filter(payment__in=received).exclude(invoice__in=sent).order_by()
        .values_list("payment_id").annotate(Sum("amount_minor"))
    )  # fmt: skip
    for pk, currency, on, reference, total in received.values_list(
        "id", "currency", "received_on", "reference", "amount_minor"
    ):
        if amount := total - unsent.get(pk, 0):
            entries[currency].append((on, 2, "payment", reference, -amount))
    late: dict[str, int] = defaultdict(int)
    for i in found:
        late[i.currency] += i.owed_minor if i.status == "overdue" else 0
    out = []
    for currency, rows in sorted(entries.items()):
        balance, lines = 0, []
        for on, _, kind, reference, amount in sorted(rows):
            balance += amount
            lines.append(StatementLine(kind, on, reference, amount, balance))  # type: ignore[arg-type]
        out.append(Statement(currency, balance, late[currency], lines[::-1]))
    return out
